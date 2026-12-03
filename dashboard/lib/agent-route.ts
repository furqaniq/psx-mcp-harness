/**
 * Request validation and JSON shaping for `POST /api/agent`.
 *
 * Dependencies are injected so route tests run offline with fake config,
 * model, and MCP gateways.
 */

import type {
  AgentConfigResult,
  AgentFailureBody,
  AgentHistoryMessage,
  AgentRequestPayload,
  AgentResponseBody,
} from "./agent-contract";
import {
  AGENT_MAX_BODY_BYTES,
  AGENT_MAX_HISTORY_CONTENT,
  AGENT_MAX_HISTORY_ENTRIES,
  AGENT_MAX_QUESTION_LENGTH,
  isRecord,
} from "./agent-contract";
import { redactSecrets } from "./agent-loop";
import type { RunAgentInput } from "./agent-runner";

export interface AgentRouteDependencies {
  loadConfig: (
    env?: Record<string, string | undefined>,
  ) => AgentConfigResult;
  runAgent: (input: RunAgentInput) => Promise<AgentResponseBody>;
}

export async function handleAgentRequest(
  request: Request,
  dependencies: AgentRouteDependencies,
): Promise<Response> {
  let raw: string;
  try {
    raw = await request.text();
  } catch {
    return invalidRequest("Could not read the request body.");
  }

  if (raw.length > AGENT_MAX_BODY_BYTES) {
    return invalidRequest("The request body is too large.");
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return invalidRequest("The request body must be valid JSON.");
  }

  const validated = validatePayload(parsed);
  if (!validated.ok) {
    return invalidRequest(validated.message);
  }

  const configResult = dependencies.loadConfig(process.env);
  if (!configResult.ok) {
    return jsonResponse(
      failureBody(configResult.kind, configResult.message),
      503,
    );
  }

  const config = configResult.config;
  let body: AgentResponseBody;
  try {
    body = await dependencies.runAgent({
      question: validated.payload.question,
      history: validated.payload.history ?? [],
      config,
    });
  } catch (error) {
    const detail = error instanceof Error ? error.message : String(error);
    body = failureBody(
      "mcp_error",
      redactSecrets(`The agent request failed: ${detail.slice(0, 2_000)}`, [
        config.apiKey,
        config.mcpAuthToken ?? "",
      ]),
    );
  }

  return jsonResponse(body, body.ok ? 200 : statusForKind(body.error.kind));
}

export type ValidateResult =
  | { ok: true; payload: AgentRequestPayload }
  | { ok: false; message: string };

export function validatePayload(value: unknown): ValidateResult {
  if (!isRecord(value)) {
    return { ok: false, message: "The request body must be a JSON object." };
  }

  const question = value.question;
  if (typeof question !== "string") {
    return { ok: false, message: "`question` must be a string." };
  }
  const trimmed = question.trim();
  if (!trimmed) {
    return { ok: false, message: "`question` must not be empty." };
  }
  if (trimmed.length > AGENT_MAX_QUESTION_LENGTH) {
    return {
      ok: false,
      message: `\`question\` must be at most ${AGENT_MAX_QUESTION_LENGTH} characters.`,
    };
  }

  const historyValue = value.history;
  const history: AgentHistoryMessage[] = [];
  if (historyValue !== undefined) {
    if (!Array.isArray(historyValue)) {
      return { ok: false, message: "`history` must be an array." };
    }
    if (historyValue.length > AGENT_MAX_HISTORY_ENTRIES) {
      return {
        ok: false,
        message: `\`history\` must have at most ${AGENT_MAX_HISTORY_ENTRIES} entries.`,
      };
    }
    for (const [index, entry] of historyValue.entries()) {
      if (!isRecord(entry)) {
        return {
          ok: false,
          message: `\`history[${index}]\` must be an object.`,
        };
      }
      if (entry.role !== "user" && entry.role !== "assistant") {
        return {
          ok: false,
          message: `\`history[${index}].role\` must be "user" or "assistant".`,
        };
      }
      if (typeof entry.content !== "string") {
        return {
          ok: false,
          message: `\`history[${index}].content\` must be a string.`,
        };
      }
      if (entry.content.length > AGENT_MAX_HISTORY_CONTENT) {
        return {
          ok: false,
          message: `\`history[${index}].content\` must be at most ${AGENT_MAX_HISTORY_CONTENT} characters.`,
        };
      }
      history.push({ role: entry.role, content: entry.content });
    }
  }

  return { ok: true, payload: { question: trimmed, history } };
}

export function statusForKind(kind: string): number {
  if (kind === "invalid_request") {
    return 400;
  }
  if (kind === "rate_limited") {
    return 429;
  }
  if (kind === "not_configured") {
    return 503;
  }
  if (kind === "timeout") {
    return 504;
  }
  return 502;
}

function invalidRequest(message: string): Response {
  return jsonResponse(failureBody("invalid_request", message), 400);
}

function failureBody(kind: string, message: string): AgentFailureBody {
  return {
    ok: false,
    error: { kind, message },
    toolCalls: [],
    results: [],
  };
}

function jsonResponse(body: AgentResponseBody, status: number): Response {
  return Response.json(body, {
    status,
    headers: { "cache-control": "no-store" },
  });
}

