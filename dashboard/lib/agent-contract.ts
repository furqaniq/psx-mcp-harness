/**
 * Wire contract shared by the browser chat and the `/api/agent` route.
 *
 * This module is intentionally free of Node-only imports so the client can
 * import the types without pulling a secret-bearing module into its bundle.
 */

export type AgentCacheState = "hit" | "miss" | "stale" | "n/a";

export type AgentToolCallStatus = "ok" | "failed";

export type AgentRowTone = "pos" | "neg" | "neutral";

export interface AgentToolCall {
  name: string;
  arguments: Record<string, unknown>;
  latencyMs: number;
  cache: AgentCacheState;
  status: AgentToolCallStatus;
  errorKind?: string;
}

export interface AgentResultRow {
  label: string;
  value: string;
  tone?: AgentRowTone;
}

export interface AgentResult {
  tool: string;
  title: string;
  rows: AgentResultRow[];
  source: string;
  sourceUrl: string;
  dataTimestamp: string;
  disclaimer: string;
}

export interface AgentMeta {
  source: string;
  sourceUrl: string;
  dataTimestamp: string;
  disclaimer: string;
}

export interface AgentTurnSuccess {
  answer: string;
  toolCalls: AgentToolCall[];
  results: AgentResult[];
}

export interface AgentFailureError {
  kind: string;
  message: string;
}

export interface AgentSuccessBody {
  ok: true;
  turn: AgentTurnSuccess;
  meta: AgentMeta;
}

export interface AgentFailureBody {
  ok: false;
  error: AgentFailureError;
  toolCalls: AgentToolCall[];
  results: AgentResult[];
}

export type AgentResponseBody = AgentSuccessBody | AgentFailureBody;

export interface AgentHistoryMessage {
  role: "user" | "assistant";
  content: string;
}

export interface AgentRequestPayload {
  question: string;
  history?: AgentHistoryMessage[];
}

export interface AgentConfig {
  apiKey: string;
  mcpUrl: string;
  mcpAuthToken?: string;
  model: string;
  timeoutMs: number;
}

export type AgentConfigResult =
  | { ok: true; config: AgentConfig }
  | { ok: false; kind: "not_configured"; message: string };

export const AGENT_DEFAULT_MODEL = "gemini-3.5-flash-lite";
export const AGENT_DEFAULT_TIMEOUT_MS = 45_000;
export const AGENT_MAX_QUESTION_LENGTH = 1_000;
export const AGENT_MAX_HISTORY_ENTRIES = 10;
export const AGENT_MAX_HISTORY_CONTENT = 4_000;
export const AGENT_MAX_BODY_BYTES = 100_000;
export const AGENT_MAX_TOOL_ROUNDS = 3;

export function isAgentResponseBody(value: unknown): value is AgentResponseBody {
  if (!isRecord(value) || typeof value.ok !== "boolean") {
    return false;
  }
  if (value.ok) {
    return (
      isRecord(value.turn) &&
      typeof value.turn.answer === "string" &&
      Array.isArray(value.turn.toolCalls) &&
      Array.isArray(value.turn.results) &&
      isRecord(value.meta)
    );
  }
  return (
    isRecord(value.error) &&
    typeof value.error.kind === "string" &&
    typeof value.error.message === "string" &&
    Array.isArray(value.toolCalls) &&
    Array.isArray(value.results)
  );
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
