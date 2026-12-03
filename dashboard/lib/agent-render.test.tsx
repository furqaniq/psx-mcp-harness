import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { AgentChatView, formatAnswer } from "../components/agent-chat-view";
import type { AgentChatState } from "./agent-state";
import { initialChatState } from "./agent-state";

const meta = {
  source: "PSX Data Portal",
  sourceUrl: "https://dps.psx.com.pk",
  dataTimestamp: "2026-11-24T00:00:00Z",
  disclaimer: "Not investment advice. Data may be delayed.",
};

function resolvedState(): AgentChatState {
  return {
    nextId: 3,
    turns: [
      {
        id: "turn-1",
        role: "user",
        content: "What is the P/E ratio for HBL?",
      },
      {
        id: "turn-2",
        role: "assistant",
        status: "resolved",
        answer: "HBL trades at a P/E of 5.30.",
        toolCalls: [
          {
            name: "get_company_financials",
            arguments: { symbol: "HBL" },
            latencyMs: 418,
            cache: "hit",
            status: "ok",
          },
        ],
        results: [
          {
            tool: "get_company_financials",
            title: "Habib Bank Limited (HBL)",
            rows: [
              { label: "EPS TTM", value: "24.18 PKR" },
              { label: "P/E (TTM)", value: "5.30" },
            ],
            ...meta,
          },
        ],
        meta,
      },
    ],
  };
}

describe("AgentChatView SSR", () => {
  it("formats model markdown as readable plain text", () => {
    expect(formatAnswer("### Heading\n**P/E** is 6.47\n* one\n---")).toBe(
      "Heading\nP/E is 6.47\n• one",
    );
  });

  it("renders the empty state and example buttons", () => {
    const html = renderToStaticMarkup(
      <AgentChatView
        state={initialChatState()}
        onChange={() => undefined}
      />,
    );

    expect(html).toContain("Ask the market.");
    expect(html).toContain("Ask about a price");
    expect(html).toContain("OGDC price");
    expect(html).toContain("HBL fundamentals");
    expect(html).toContain("Cement sector");
    expect(html).toContain("Your question");
    expect(html).toContain('aria-live="polite"');
    expect(html).toContain("Conversation transcript");
  });

  it("renders a pending indicator while a tool resolves", () => {
    const html = renderToStaticMarkup(
      <AgentChatView
        state={{
          nextId: 3,
          turns: [
            { id: "turn-1", role: "user", content: "What is HBL?" },
            {
              id: "turn-2",
              role: "assistant",
              status: "pending",
              question: "What is HBL?",
            },
          ],
        }}
        onChange={() => undefined}
      />,
    );

    expect(html).toContain("working");
    expect(html).toContain("resolving tool");
    expect(html).toContain("disabled");
    expect(html).toContain('aria-label="Agent working"');
    expect(html).toContain('role="status"');
    expect(html).toContain('aria-label="Agent turn"');
  });

  it("renders the tool trace, data slip, and provenance before the answer", () => {
    const html = renderToStaticMarkup(
      <AgentChatView
        state={resolvedState()}
        onChange={() => undefined}
      />,
    );

    expect(html).toContain("get_company_financials");
    expect(html).toContain("{&quot;symbol&quot;:&quot;HBL&quot;}");
    expect(html).toContain("418 ms · hit");
    expect(html).toContain("Habib Bank Limited (HBL)");
    expect(html).toContain("EPS TTM");
    expect(html).toContain("24.18 PKR");
    expect(html).toContain("PSX Data Portal");
    expect(html).toContain("2026-11-24T00:00:00Z");
    expect(html).toContain("Not investment advice. Data may be delayed.");
    expect(html).toContain('aria-label="Your turn"');
    expect(html).toContain('aria-label="Agent turn"');
    expect(html).toContain('aria-label="Tool call"');
    expect(html).toContain('aria-label="Validated data"');
    expect(html).toContain('aria-label="Answer"');

    const traceIndex = html.indexOf("get_company_financials");
    const slipIndex = html.indexOf("Habib Bank Limited (HBL)");
    const answerIndex = html.indexOf("HBL trades at a P/E of 5.30.");
    expect(traceIndex).toBeGreaterThan(-1);
    expect(slipIndex).toBeGreaterThan(traceIndex);
    expect(answerIndex).toBeGreaterThan(slipIndex);
  });

  it("does not render a non-http source URL as a link target", () => {
    const state = resolvedState();
    const turn = state.turns[1];
    if (turn.role !== "assistant" || turn.status !== "resolved") {
      throw new Error("expected a resolved assistant turn");
    }
    turn.results[0] = {
      ...turn.results[0],
      sourceUrl: "javascript:alert(1)",
    };

    const html = renderToStaticMarkup(
      <AgentChatView state={state} onChange={() => undefined} />,
    );

    expect(html).toContain("PSX Data Portal");
    expect(html).not.toContain("javascript:");
  });

  it("renders a failed call as an assistant turn with a typed reason", () => {
    const html = renderToStaticMarkup(
      <AgentChatView
        state={{
          nextId: 3,
          turns: [
            { id: "turn-1", role: "user", content: "What is NOPE?" },
            {
              id: "turn-2",
              role: "assistant",
              status: "failed",
              error: {
                kind: "unknown_symbol",
                message: "Unknown symbol NOPE.",
              },
              toolCalls: [
                {
                  name: "get_quote",
                  arguments: { symbol: "NOPE" },
                  latencyMs: 96,
                  cache: "miss",
                  status: "failed",
                  errorKind: "unknown_symbol",
                },
              ],
              results: [],
            },
          ],
        }}
        onChange={() => undefined}
      />,
    );

    expect(html).toContain("tool failed");
    expect(html).toContain("unknown_symbol");
    expect(html).toContain("Unknown symbol NOPE.");
    expect(html).toContain("96 ms · miss");
    expect(html).toContain('aria-label="Agent failure"');
    expect(html).toContain('aria-label="Failed tool call"');
  });
});
