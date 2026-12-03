import "server-only";

/**
 * Orchestrates one agent request: connect to MCP, run the model/tool loop under
 * an overall deadline, and close the MCP client in `finally`.
 */

import type {
  AgentConfig,
  AgentFailureBody,
  AgentHistoryMessage,
  AgentResponseBody,
} from "./agent-contract";
import {
  connectAgentMcp,
  createGeminiModel,
  type ConnectedMcp,
} from "./agent-gateways";
import { runAgentConversation, type AgentModelGateway } from "./agent-loop";
import { redactSecrets } from "./agent-loop";
import { TimeoutError, withDeadline } from "./agent-timeout";

export interface RunAgentInput {
  question: string;
  history: AgentHistoryMessage[];
  config: AgentConfig;
}

export interface RunAgentDependencies {
  connectMcp: (config: AgentConfig, signal?: AbortSignal) => Promise<ConnectedMcp>;
  createModel: (config: AgentConfig, signal?: AbortSignal) => AgentModelGateway;
}

const DEFAULT_DEPENDENCIES: RunAgentDependencies = {
  connectMcp: connectAgentMcp,
  createModel: createGeminiModel,
};

export async function runAgent(
  input: RunAgentInput,
  dependencies: RunAgentDependencies = DEFAULT_DEPENDENCIES,
): Promise<AgentResponseBody> {
  const { config } = input;
  const secrets = [config.apiKey, config.mcpAuthToken ?? ""];
  const startedAt = Date.now();
  const controller = new AbortController();
  const abortTimer = setTimeout(() => controller.abort(), config.timeoutMs);
  let mcp: ConnectedMcp | null = null;

  try {
    try {
      mcp = await withDeadline(
        dependencies.connectMcp(config, controller.signal),
        config.timeoutMs,
      );
    } catch (error) {
      const kind = error instanceof TimeoutError ? "timeout" : "mcp_error";
      return failure(
        kind,
        errorText(
          kind === "timeout"
            ? "Connecting to the MCP server timed out."
            : "Could not connect to the MCP server",
          error,
        ),
        secrets,
      );
    }

    const remaining = config.timeoutMs - (Date.now() - startedAt);
    if (remaining <= 0) {
      return failure("timeout", "The agent request exceeded its deadline.", secrets);
    }

    return await withDeadline(
      runAgentConversation({
        question: input.question,
        history: input.history,
        modelName: config.model,
        model: dependencies.createModel(config, controller.signal),
        mcp,
        secrets,
      }),
      remaining,
    );
  } catch (error) {
    if (error instanceof TimeoutError) {
      return failure(
        "timeout",
        "The agent request exceeded its deadline.",
        secrets,
      );
    }
    return failure(
      "mcp_error",
      errorText("The agent request failed", error),
      secrets,
    );
  } finally {
    clearTimeout(abortTimer);
    if (mcp) {
      // A hung DELETE/close must not hold the response open past the budget.
      await withDeadline(mcp.close(), 1_000).catch(() => undefined);
    }
  }
}

function failure(
  kind: string,
  message: string,
  secrets: string[],
): AgentFailureBody {
  return {
    ok: false,
    error: {
      kind,
      message: redactSecrets(message.slice(0, 2_000), secrets),
    },
    toolCalls: [],
    results: [],
  };
}

function errorText(prefix: string, error: unknown): string {
  const detail = error instanceof Error ? error.message : String(error);
  return `${prefix}: ${detail}`;
}
