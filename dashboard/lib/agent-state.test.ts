import { describe, expect, it } from "vitest";
import type { AgentResponseBody } from "./agent-contract";
import {
  canClear,
  clearChat,
  hasPendingTurn,
  historyFromTurns,
  initialChatState,
  resolveTurn,
  submitQuestion,
} from "./agent-state";

function success(answer: string): AgentResponseBody {
  return {
    ok: true,
    turn: { answer, toolCalls: [], results: [] },
    meta: {
      source: "PSX Data Portal",
      sourceUrl: "https://example.test",
      dataTimestamp: "2026-11-25T14:29:00Z",
      disclaimer: "Not investment advice.",
    },
  };
}

function failure(kind: string, message: string): AgentResponseBody {
  return {
    ok: false,
    error: { kind, message },
    toolCalls: [],
    results: [],
  };
}

describe("agent chat state", () => {
  it("appends a user turn and a pending assistant turn", () => {
    const submitted = submitQuestion(initialChatState(), "  What is OGDC?  ");

    expect(submitted.pendingId).not.toBeNull();
    expect(submitted.state.turns).toHaveLength(2);
    expect(submitted.state.turns[0]).toMatchObject({
      role: "user",
      content: "What is OGDC?",
    });
    expect(submitted.state.turns[1]).toMatchObject({
      role: "assistant",
      status: "pending",
    });
    expect(hasPendingTurn(submitted.state)).toBe(true);
    expect(canClear(submitted.state)).toBe(false);
  });

  it("ignores empty and concurrent submissions", () => {
    const empty = submitQuestion(initialChatState(), "   ");
    expect(empty.pendingId).toBeNull();
    expect(empty.state.turns).toHaveLength(0);

    const first = submitQuestion(initialChatState(), "first");
    const second = submitQuestion(first.state, "second");
    expect(second.pendingId).toBeNull();
    expect(second.state).toBe(first.state);
  });

  it("replaces the pending turn with a resolved answer", () => {
    const submitted = submitQuestion(initialChatState(), "What is HBL?");
    const pendingId = submitted.pendingId as string;

    const resolved = resolveTurn(
      submitted.state,
      pendingId,
      success("HBL trades at 142.55 PKR."),
    );

    expect(resolved.turns).toHaveLength(2);
    expect(resolved.turns[1]).toMatchObject({
      id: pendingId,
      role: "assistant",
      status: "resolved",
      answer: "HBL trades at 142.55 PKR.",
    });
    expect(hasPendingTurn(resolved)).toBe(false);
    expect(canClear(resolved)).toBe(true);
  });

  it("replaces the pending turn with a typed failure", () => {
    const submitted = submitQuestion(initialChatState(), "What is NOPE?");
    const pendingId = submitted.pendingId as string;

    const resolved = resolveTurn(
      submitted.state,
      pendingId,
      failure("unknown_symbol", "No such symbol."),
    );

    expect(resolved.turns[1]).toMatchObject({
      status: "failed",
      error: { kind: "unknown_symbol", message: "No such symbol." },
    });
  });

  it("appends a second question after the first resolves", () => {
    const first = submitQuestion(initialChatState(), "first");
    const afterFirst = resolveTurn(
      first.state,
      first.pendingId as string,
      success("one"),
    );
    const second = submitQuestion(afterFirst, "second");
    const afterSecond = resolveTurn(
      second.state,
      second.pendingId as string,
      success("two"),
    );

    expect(afterSecond.turns.map((turn) => turn.role)).toEqual([
      "user",
      "assistant",
      "user",
      "assistant",
    ]);
    expect(afterSecond.turns.map((turn) => turn.id)).toHaveLength(4);
    expect(historyFromTurns(afterSecond)).toEqual([
      { role: "user", content: "first" },
      { role: "assistant", content: "one" },
      { role: "user", content: "second" },
      { role: "assistant", content: "two" },
    ]);
  });

  it("clears to the empty state when idle", () => {
    const cleared = clearChat();
    expect(cleared.turns).toHaveLength(0);
    expect(cleared).toEqual(initialChatState());
  });

  it("does not expose pending turns and records a failed turn as a short assistant message", () => {
    const submitted = submitQuestion(initialChatState(), "question");
    expect(historyFromTurns(submitted.state)).toEqual([
      { role: "user", content: "question" },
    ]);

    const failed = resolveTurn(
      submitted.state,
      submitted.pendingId as string,
      failure("mcp_error", "down"),
    );
    expect(historyFromTurns(failed)).toEqual([
      { role: "user", content: "question" },
      {
        role: "assistant",
        content: "The previous request failed (mcp_error): down",
      },
    ]);
  });
});
