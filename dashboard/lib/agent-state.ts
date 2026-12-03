/**
 * Pure chat state machine.
 *
 * The transcript lives only in this React state for the current page session:
 * no storage, no cookies, no server session. Reloading starts empty.
 */

import type {
  AgentHistoryMessage,
  AgentMeta,
  AgentResponseBody,
  AgentResult,
  AgentToolCall,
} from "./agent-contract";

export interface AgentUserTurn {
  id: string;
  role: "user";
  content: string;
}

export interface AgentPendingTurn {
  id: string;
  role: "assistant";
  status: "pending";
  question: string;
}

export interface AgentResolvedTurn {
  id: string;
  role: "assistant";
  status: "resolved";
  answer: string;
  toolCalls: AgentToolCall[];
  results: AgentResult[];
  meta?: AgentMeta;
}

export interface AgentFailedTurn {
  id: string;
  role: "assistant";
  status: "failed";
  error: { kind: string; message: string };
  toolCalls: AgentToolCall[];
  results: AgentResult[];
}

export type AgentTurn =
  | AgentUserTurn
  | AgentPendingTurn
  | AgentResolvedTurn
  | AgentFailedTurn;

export interface AgentChatState {
  turns: AgentTurn[];
  nextId: number;
}

export function initialChatState(): AgentChatState {
  return { turns: [], nextId: 1 };
}

export function hasPendingTurn(state: AgentChatState): boolean {
  return state.turns.some(
    (turn) => turn.role === "assistant" && turn.status === "pending",
  );
}

export function canClear(state: AgentChatState): boolean {
  return !hasPendingTurn(state);
}

export interface SubmitResult {
  state: AgentChatState;
  pendingId: string | null;
}

export function submitQuestion(
  state: AgentChatState,
  rawQuestion: string,
): SubmitResult {
  const question = rawQuestion.trim();
  if (!question || hasPendingTurn(state)) {
    return { state, pendingId: null };
  }

  const userId = `turn-${state.nextId}`;
  const pendingId = `turn-${state.nextId + 1}`;
  const userTurn: AgentUserTurn = {
    id: userId,
    role: "user",
    content: question,
  };
  const pendingTurn: AgentPendingTurn = {
    id: pendingId,
    role: "assistant",
    status: "pending",
    question,
  };

  return {
    state: {
      turns: [...state.turns, userTurn, pendingTurn],
      nextId: state.nextId + 2,
    },
    pendingId,
  };
}

export function resolveTurn(
  state: AgentChatState,
  pendingId: string,
  body: AgentResponseBody,
): AgentChatState {
  const index = state.turns.findIndex(
    (turn) =>
      turn.id === pendingId &&
      turn.role === "assistant" &&
      turn.status === "pending",
  );
  if (index === -1) {
    return state;
  }

  const resolved: AgentResolvedTurn | AgentFailedTurn = body.ok
    ? {
        id: pendingId,
        role: "assistant",
        status: "resolved",
        answer: body.turn.answer,
        toolCalls: body.turn.toolCalls,
        results: body.turn.results,
        meta: body.meta,
      }
    : {
        id: pendingId,
        role: "assistant",
        status: "failed",
        error: body.error,
        toolCalls: body.toolCalls,
        results: body.results,
      };

  const turns = state.turns.slice();
  turns[index] = resolved;
  return { ...state, turns };
}

export function clearChat(): AgentChatState {
  return initialChatState();
}

/** Last N completed user/assistant pairs, oldest first, for the next request. */
export function historyFromTurns(
  state: AgentChatState,
  limit = 10,
): AgentHistoryMessage[] {
  const messages: AgentHistoryMessage[] = [];
  for (const turn of state.turns) {
    if (turn.role === "user") {
      messages.push({ role: "user", content: turn.content });
    } else if (turn.role === "assistant" && turn.status === "resolved") {
      messages.push({ role: "assistant", content: turn.answer });
    } else if (turn.role === "assistant" && turn.status === "failed") {
      messages.push({
        role: "assistant",
        content: `The previous request failed (${turn.error.kind}): ${turn.error.message}`,
      });
    }
  }
  return messages.slice(-limit);
}
