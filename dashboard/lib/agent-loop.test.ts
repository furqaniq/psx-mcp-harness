import { describe, expect, it } from "vitest";
import type { AgentHistoryMessage } from "./agent-contract";
import type {
  AgentMcpGateway,
  AgentModelCall,
  AgentModelGateway,
  AgentModelTurn,
  AgentToolSchema,
} from "./agent-loop";
import { runAgentConversation } from "./agent-loop";

const TOOLS: AgentToolSchema[] = [
  {
    name: "get_quote",
    description: "Return a quote.",
    inputSchema: {
      type: "object",
      properties: { symbol: { type: "string" } },
      required: ["symbol"],
    },
  },
];

const QUOTE_PAYLOAD = {
  ok: true,
  quote: {
    symbol: "OGDC",
    name: "Oil & Gas Development Company",
    price: 142.55,
    change: 3.2,
    change_percent: 2.3,
    open: 139.8,
    high: 143.1,
    low: 139.4,
    volume: 4_812_900,
    data_timestamp: "2026-11-25T14:29:00Z",
  },
  meta: {
    source: { name: "PSX Data Portal", url: "https://dps.psx.com.pk" },
    dataTimestamp: "2026-11-25T14:29:00Z",
    cache: { status: "hit" },
    disclaimer: { text: "Not investment advice." },
  },
};

class FakeMcp implements AgentMcpGateway {
  readonly calls: Array<{ name: string; args: Record<string, unknown> }> = [];
  listToolsError: Error | null = null;

  constructor(
    private readonly handler: (
      name: string,
      args: Record<string, unknown>,
    ) => unknown | Promise<unknown>,
  ) {}

  async listTools(): Promise<AgentToolSchema[]> {
    if (this.listToolsError) {
      throw this.listToolsError;
    }
    return TOOLS;
  }

  async callTool(name: string, args: Record<string, unknown>): Promise<unknown> {
    this.calls.push({ name, args });
    return this.handler(name, args);
  }
}

class ScriptedModel implements AgentModelGateway {
  readonly requests: AgentModelCall[] = [];

  constructor(private readonly turns: Array<AgentModelTurn | Error>) {}

  async generate(call: AgentModelCall): Promise<AgentModelTurn> {
    this.requests.push(call);
    const next = this.turns.shift();
    if (next === undefined) {
      throw new Error("No scripted turn left.");
    }
    if (next instanceof Error) {
      throw next;
    }
    return next;
  }
}

function callTurn(name: string, args: Record<string, unknown>): AgentModelTurn {
  return {
    content: { role: "model", parts: [{ functionCall: { name, args } }] },
    text: "",
    calls: [{ name, args }],
  };
}

function textTurn(text: string): AgentModelTurn {
  return {
    content: { role: "model", parts: [{ text }] },
    text,
    calls: [],
  };
}

function incrementingClock(): () => number {
  let tick = 0;
  return () => {
    tick += 50;
    return tick;
  };
}

function run(
  model: AgentModelGateway,
  mcp: AgentMcpGateway,
  overrides: Partial<Parameters<typeof runAgentConversation>[0]> = {},
) {
  return runAgentConversation({
    question: "What is OGDC?",
    history: [],
    modelName: "gemini-3.5-flash-lite",
    model,
    mcp,
    now: incrementingClock(),
    ...overrides,
  });
}

describe("runAgentConversation", () => {
  it("runs a tool call, preserves model content, and returns trace plus summary", async () => {
    const first = callTurn("get_quote", { symbol: "OGDC" });
    const model = new ScriptedModel([
      first,
      textTurn("OGDC is trading at 142.55 PKR."),
    ]);
    const mcp = new FakeMcp(() => QUOTE_PAYLOAD);

    const body = await run(model, mcp);

    expect(body.ok).toBe(true);
    if (!body.ok) {
      return;
    }
    expect(body.turn.answer).toContain("142.55");
    expect(body.turn.toolCalls).toHaveLength(1);
    expect(body.turn.toolCalls[0]).toMatchObject({
      name: "get_quote",
      arguments: { symbol: "OGDC" },
      latencyMs: 50,
      cache: "hit",
      status: "ok",
    });
    expect(body.turn.results[0].tool).toBe("get_quote");
    expect(body.meta.source).toBe("PSX Data Portal");

    expect(mcp.calls).toEqual([{ name: "get_quote", args: { symbol: "OGDC" } }]);
    expect(model.requests).toHaveLength(2);
    expect(model.requests[0].forceToolCall).toBe(true);
    expect(model.requests[1].forceToolCall).toBe(false);
    expect(model.requests[1].contents[1]).toBe(first.content);
    expect(model.requests[1].contents[2]).toMatchObject({
      role: "user",
      parts: [
        {
          functionResponse: {
            name: "get_quote",
            response: QUOTE_PAYLOAD,
          },
        },
      ],
    });
  });

  it("stops on an ok:false tool payload and keeps the failed trace", async () => {
    const model = new ScriptedModel([
      callTurn("get_quote", { symbol: "NOPE" }),
    ]);
    const mcp = new FakeMcp(() => ({
      ok: false,
      error: { kind: "unknown_symbol", message: "Unknown symbol NOPE." },
      meta: { cache: { status: "miss" } },
    }));

    const body = await run(model, mcp);

    expect(body.ok).toBe(false);
    if (body.ok) {
      return;
    }
    expect(body.error).toEqual({
      kind: "unknown_symbol",
      message: "get_quote: Unknown symbol NOPE.",
    });
    expect(body.toolCalls[0]).toMatchObject({
      status: "failed",
      cache: "miss",
      errorKind: "unknown_symbol",
    });
    expect(body.results).toEqual([]);
    expect(model.requests).toHaveLength(1);
  });

  it("maps an MCP call throw to mcp_error", async () => {
    const model = new ScriptedModel([
      callTurn("get_quote", { symbol: "OGDC" }),
    ]);
    const mcp = new FakeMcp(() => {
      throw new Error("socket closed");
    });

    const body = await run(model, mcp);

    expect(body.ok).toBe(false);
    if (body.ok) {
      return;
    }
    expect(body.error.kind).toBe("mcp_error");
    expect(body.error.message).toContain("socket closed");
    expect(body.toolCalls[0]).toMatchObject({
      status: "failed",
      errorKind: "mcp_error",
    });
  });

  it("maps an MCP listTools throw to mcp_error", async () => {
    const mcp = new FakeMcp(() => QUOTE_PAYLOAD);
    mcp.listToolsError = new Error("handshake failed");

    const body = await run(new ScriptedModel([]), mcp);

    expect(body.ok).toBe(false);
    if (!body.ok) {
      expect(body.error.kind).toBe("mcp_error");
      expect(body.error.message).toContain("handshake failed");
    }
  });

  it("maps a model throw to model_error", async () => {
    const body = await run(
      new ScriptedModel([new Error("upstream exploded")]),
      new FakeMcp(() => QUOTE_PAYLOAD),
    );

    expect(body.ok).toBe(false);
    if (!body.ok) {
      expect(body.error.kind).toBe("model_error");
      expect(body.error.message).toContain("upstream exploded");
    }
  });

  it("maps an empty answer to model_error", async () => {
    const body = await run(
      new ScriptedModel([textTurn("   ")]),
      new FakeMcp(() => QUOTE_PAYLOAD),
    );

    expect(body.ok).toBe(false);
    if (!body.ok) {
      expect(body.error.kind).toBe("model_error");
      expect(body.error.message).toContain("empty answer");
    }
  });

  it("maps a 429 model error to rate_limited", async () => {
    const error = new Error("429 RESOURCE_EXHAUSTED");
    (error as Error & { status: number }).status = 429;
    const body = await run(
      new ScriptedModel([error]),
      new FakeMcp(() => QUOTE_PAYLOAD),
    );

    expect(body.ok).toBe(false);
    if (!body.ok) {
      expect(body.error.kind).toBe("rate_limited");
    }
  });

  it("passes history to the model as text turns", async () => {
    const history: AgentHistoryMessage[] = [
      { role: "user", content: "earlier question" },
      { role: "assistant", content: "earlier answer" },
    ];
    const model = new ScriptedModel([
      callTurn("get_quote", { symbol: "OGDC" }),
      textTurn("fresh answer"),
    ]);

    const body = await run(model, new FakeMcp(() => QUOTE_PAYLOAD), { history });

    expect(body.ok).toBe(true);
    expect(model.requests[0].contents.slice(0, 3)).toEqual([
      { role: "user", parts: [{ text: "earlier question" }] },
      { role: "model", parts: [{ text: "earlier answer" }] },
      { role: "user", parts: [{ text: "What is OGDC?" }] },
    ]);
  });

  it("rejects a first-round answer that did not call a tool", async () => {
    const model = new ScriptedModel([textTurn("I think OGDC is doing fine.")]);

    const body = await run(model, new FakeMcp(() => QUOTE_PAYLOAD));

    expect(body.ok).toBe(false);
    if (!body.ok) {
      expect(body.error.kind).toBe("model_error");
      expect(body.error.message).toContain("without requesting a tool");
      expect(body.toolCalls).toEqual([]);
    }
  });

  it("bounds the loop at three rounds", async () => {
    const model = new ScriptedModel([
      callTurn("get_quote", { symbol: "OGDC" }),
      callTurn("get_quote", { symbol: "OGDC" }),
      callTurn("get_quote", { symbol: "OGDC" }),
      callTurn("get_quote", { symbol: "OGDC" }),
    ]);
    const mcp = new FakeMcp(() => QUOTE_PAYLOAD);

    const body = await run(model, mcp);

    expect(body.ok).toBe(false);
    if (!body.ok) {
      expect(body.error.kind).toBe("model_error");
      expect(body.error.message).toContain("3 tool rounds");
    }
    expect(model.requests).toHaveLength(3);
    expect(mcp.calls).toHaveLength(3);
  });

  it("redacts secrets from returned failure messages", async () => {
    const secret = "AIza-super-secret-key";
    const body = await run(
      new ScriptedModel([new Error(`bad key ${secret}`)]),
      new FakeMcp(() => QUOTE_PAYLOAD),
      { secrets: [secret] },
    );

    expect(body.ok).toBe(false);
    if (!body.ok) {
      expect(body.error.message).not.toContain(secret);
      expect(body.error.message).toContain("[redacted]");
    }
  });

  it("maps invalid tool payloads to invalid_payload", async () => {
    const model = new ScriptedModel([
      callTurn("get_quote", { symbol: "OGDC" }),
    ]);
    const body = await run(
      model,
      new FakeMcp(() => "not json"),
    );

    expect(body.ok).toBe(false);
    if (!body.ok) {
      expect(body.error.kind).toBe("invalid_payload");
      expect(body.toolCalls[0]).toMatchObject({
        status: "failed",
        errorKind: "invalid_payload",
      });
    }
  });
});
