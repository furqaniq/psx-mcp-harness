/**
 * Provider-agnostic model/tool loop.
 *
 * The loop is deliberately free of SDK imports so tests can inject a fake MCP
 * gateway and a fake model gateway. Real adapters live in `agent-gateways.ts`.
 */

import type {
  AgentFailureBody,
  AgentHistoryMessage,
  AgentMeta,
  AgentResponseBody,
  AgentResult,
  AgentToolCall,
} from "./agent-contract";
import { AGENT_MAX_TOOL_ROUNDS } from "./agent-contract";
import {
  deriveCache,
  parseToolPayload,
  payloadError,
  summarizeTool,
} from "./agent-summaries";

export interface AgentToolSchema {
  name: string;
  description?: string;
  inputSchema: Record<string, unknown>;
}

export interface AgentFunctionCall {
  name: string;
  args: Record<string, unknown>;
}

export interface AgentModelTurn {
  /** The exact `candidates[0].content` object from the model response. */
  content: unknown;
  text: string;
  calls: AgentFunctionCall[];
}

export interface AgentModelCall {
  model: string;
  contents: unknown[];
  tools: AgentToolSchema[];
  forceToolCall: boolean;
}

export interface AgentModelGateway {
  generate(call: AgentModelCall): Promise<AgentModelTurn>;
}

export interface AgentMcpGateway {
  listTools(): Promise<AgentToolSchema[]>;
  callTool(name: string, args: Record<string, unknown>): Promise<unknown>;
}

export class AgentGatewayError extends Error {
  readonly kind: string;

  constructor(kind: string, message: string) {
    super(message);
    this.name = "AgentGatewayError";
    this.kind = kind;
  }
}

export interface ConversationInput {
  question: string;
  history: AgentHistoryMessage[];
  modelName: string;
  model: AgentModelGateway;
  mcp: AgentMcpGateway;
  maxRounds?: number;
  secrets?: string[];
  now?: () => number;
}

const MAX_ERROR_LENGTH = 2_000;
const FALLBACK_META: AgentMeta = {
  source: "PSX MCP",
  sourceUrl: "",
  dataTimestamp: "n/a",
  disclaimer:
    "Not investment advice. Data may be delayed and is provided for informational purposes only.",
};

export function redactSecrets(message: string, secrets: string[] = []): string {
  let redacted = message;
  for (const secret of secrets) {
    if (typeof secret === "string" && secret.trim().length >= 4) {
      redacted = redacted.split(secret).join("[redacted]");
    }
  }
  return redacted;
}

export async function runAgentConversation(
  input: ConversationInput,
): Promise<AgentResponseBody> {
  const secrets = input.secrets ?? [];
  const now = input.now ?? (() => Date.now());
  const maxRounds = input.maxRounds ?? AGENT_MAX_TOOL_ROUNDS;
  const toolCalls: AgentToolCall[] = [];
  const results: AgentResult[] = [];

  let tools: AgentToolSchema[];
  try {
    tools = await input.mcp.listTools();
  } catch (error) {
    return failure(
      "mcp_error",
      errorMessage("MCP listTools failed", error),
      toolCalls,
      results,
      secrets,
    );
  }

  const contents: unknown[] = historyToContents(input.history);
  contents.push({ role: "user", parts: [{ text: input.question }] });

  for (let round = 0; round < maxRounds; round += 1) {
    let turn: AgentModelTurn;
    try {
      turn = await input.model.generate({
        model: input.modelName,
        contents,
        tools,
        forceToolCall: round === 0,
      });
    } catch (error) {
      const kind = classifyModelFailure(error);
      return failure(
        kind,
        errorMessage(
          kind === "rate_limited"
            ? "The model rate limit was reached"
            : "The model call failed",
          error,
        ),
        toolCalls,
        results,
        secrets,
      );
    }

    if (turn.calls.length === 0) {
      const answer = typeof turn.text === "string" ? turn.text.trim() : "";
      if (!answer) {
        return failure(
          "model_error",
          "The model returned an empty answer.",
          toolCalls,
          results,
          secrets,
        );
      }
      if (round === 0) {
        return failure(
          "model_error",
          "The model answered without requesting a tool, so the answer is not attributable to validated data.",
          toolCalls,
          results,
          secrets,
        );
      }
      return {
        ok: true,
        turn: {
          answer: redactSecrets(answer, secrets),
          toolCalls,
          results,
        },
        meta: metaFromResults(results),
      };
    }

    // Preserve the provider's exact content object; Gemini 3 thought
    // signatures live there and must survive the round trip.
    contents.push(turn.content);

    const functionResponses: Array<Record<string, unknown>> = [];
    for (const call of turn.calls) {
      const started = now();
      let raw: unknown;
      try {
        raw = await input.mcp.callTool(call.name, call.args);
      } catch (error) {
        const latencyMs = Math.max(0, Math.round(now() - started));
        toolCalls.push({
          name: call.name,
          arguments: call.args,
          latencyMs,
          cache: "n/a",
          status: "failed",
          errorKind: "mcp_error",
        });
        return failure(
          "mcp_error",
          errorMessage(`MCP tool ${call.name} failed`, error),
          toolCalls,
          results,
          secrets,
        );
      }

      const latencyMs = Math.max(0, Math.round(now() - started));
      const parsed = parseToolPayload(raw);
      if (!parsed.ok) {
        toolCalls.push({
          name: call.name,
          arguments: call.args,
          latencyMs,
          cache: "n/a",
          status: "failed",
          errorKind: parsed.kind,
        });
        return failure(
          parsed.kind,
          `${call.name}: ${parsed.message}`,
          toolCalls,
          results,
          secrets,
        );
      }

      const payload = parsed.payload;
      const cache = deriveCache(payload);
      if (payload.ok === false) {
        const error = payloadError(payload);
        toolCalls.push({
          name: call.name,
          arguments: call.args,
          latencyMs,
          cache,
          status: "failed",
          errorKind: error.kind,
        });
        return failure(
          error.kind,
          `${call.name}: ${error.message}`,
          toolCalls,
          results,
          secrets,
        );
      }

      toolCalls.push({
        name: call.name,
        arguments: call.args,
        latencyMs,
        cache,
        status: "ok",
      });
      results.push(summarizeTool(call.name, payload));
      functionResponses.push({
        functionResponse: {
          name: call.name,
          response: payload,
        },
      });
    }

    contents.push({ role: "user", parts: functionResponses });
  }

  return failure(
    "model_error",
    `The model did not produce an answer within ${maxRounds} tool rounds.`,
    toolCalls,
    results,
    secrets,
  );
}

export function historyToContents(history: AgentHistoryMessage[]): unknown[] {
  return history.slice(-10).map((message) => ({
    role: message.role === "user" ? "user" : "model",
    parts: [{ text: message.content }],
  }));
}

function metaFromResults(results: AgentResult[]): AgentMeta {
  const last = results[results.length - 1];
  if (!last) {
    return { ...FALLBACK_META };
  }
  return {
    source: last.source || FALLBACK_META.source,
    sourceUrl: last.sourceUrl || FALLBACK_META.sourceUrl,
    dataTimestamp: last.dataTimestamp || FALLBACK_META.dataTimestamp,
    disclaimer: last.disclaimer || FALLBACK_META.disclaimer,
  };
}

function failure(
  kind: string,
  message: string,
  toolCalls: AgentToolCall[],
  results: AgentResult[],
  secrets: string[],
): AgentFailureBody {
  return {
    ok: false,
    error: {
      kind,
      message: redactSecrets(message.slice(0, MAX_ERROR_LENGTH), secrets),
    },
    toolCalls,
    results,
  };
}

function classifyModelFailure(error: unknown): string {
  if (error instanceof AgentGatewayError) {
    return error.kind;
  }
  const status = (error as { status?: unknown } | null)?.status;
  if (status === 429) {
    return "rate_limited";
  }
  const message = error instanceof Error ? error.message : String(error);
  if (/\b429\b|RESOURCE_EXHAUSTED|rate limit/i.test(message)) {
    return "rate_limited";
  }
  return "model_error";
}

function errorMessage(prefix: string, error: unknown): string {
  const detail = error instanceof Error ? error.message : String(error);
  return `${prefix}: ${detail}`;
}
