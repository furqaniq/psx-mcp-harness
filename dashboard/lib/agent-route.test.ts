import { describe, expect, it } from "vitest";
import type {
  AgentConfig,
  AgentConfigResult,
  AgentResponseBody,
} from "./agent-contract";
import { handleAgentRequest, statusForKind } from "./agent-route";
import type { RunAgentInput } from "./agent-runner";

const CONFIG: AgentConfig = {
  apiKey: "test-key",
  mcpUrl: "http://127.0.0.1:8000/mcp",
  model: "gemini-3.5-flash-lite",
  timeoutMs: 1_000,
};

const SUCCESS: AgentResponseBody = {
  ok: true,
  turn: {
    answer: "HBL has a P/E of 5.30.",
    toolCalls: [
      {
        name: "get_company_financials",
        arguments: { symbol: "HBL" },
        latencyMs: 418,
        cache: "hit",
        status: "ok",
      },
    ],
    results: [],
  },
  meta: {
    source: "PSX Data Portal",
    sourceUrl: "https://dps.psx.com.pk",
    dataTimestamp: "2026-11-24T00:00:00Z",
    disclaimer: "Not investment advice.",
  },
};

function request(body: unknown, raw = false): Request {
  return new Request("http://localhost/api/agent", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: raw ? String(body) : JSON.stringify(body),
  });
}

function dependencies(options?: {
  config?: AgentConfigResult;
  run?: (input: RunAgentInput) => Promise<AgentResponseBody>;
  seen?: RunAgentInput[];
}) {
  return {
    loadConfig: () => options?.config ?? { ok: true, config: CONFIG },
    runAgent: async (input: RunAgentInput) => {
      options?.seen?.push(input);
      return options?.run ? options.run(input) : SUCCESS;
    },
  };
}

describe("POST /api/agent handler", () => {
  it("rejects malformed JSON with a typed invalid_request", async () => {
    const response = await handleAgentRequest(
      request('{"question":', true),
      dependencies(),
    );

    expect(response.status).toBe(400);
    const body = await response.json();
    expect(body).toMatchObject({
      ok: false,
      error: { kind: "invalid_request" },
      toolCalls: [],
      results: [],
    });
  });

  it("rejects an empty question", async () => {
    const response = await handleAgentRequest(
      request({ question: "   " }),
      dependencies(),
    );

    expect(response.status).toBe(400);
    expect((await response.json()).error.kind).toBe("invalid_request");
  });

  it("rejects an over-long question", async () => {
    const response = await handleAgentRequest(
      request({ question: "x".repeat(1_001) }),
      dependencies(),
    );

    expect(response.status).toBe(400);
    expect((await response.json()).error.message).toContain("1000");
  });

  it("rejects too many history entries", async () => {
    const history = Array.from({ length: 11 }, () => ({
      role: "user",
      content: "hi",
    }));
    const response = await handleAgentRequest(
      request({ question: "hello", history }),
      dependencies(),
    );

    expect(response.status).toBe(400);
    expect((await response.json()).error.message).toContain("at most 10");
  });

  it("rejects an over-long history entry", async () => {
    const history = [{ role: "user", content: "x".repeat(4_001) }];
    const response = await handleAgentRequest(
      request({ question: "hello", history }),
      dependencies(),
    );

    expect(response.status).toBe(400);
    expect((await response.json()).error.message).toContain("4000");
  });

  it("rejects invalid history roles", async () => {
    const history = [{ role: "system", content: "hi" }];
    const response = await handleAgentRequest(
      request({ question: "hello", history }),
      dependencies(),
    );

    expect(response.status).toBe(400);
    expect((await response.json()).error.message).toContain("role");
  });

  it("rejects an oversized body", async () => {
    const response = await handleAgentRequest(
      request("x".repeat(100_001), true),
      dependencies(),
    );

    expect(response.status).toBe(400);
    expect((await response.json()).error.kind).toBe("invalid_request");
  });

  it("returns not_configured with HTTP 503", async () => {
    const response = await handleAgentRequest(
      request({ question: "hello" }),
      dependencies({
        config: {
          ok: false,
          kind: "not_configured",
          message: "The model credential is not configured on the server.",
        },
      }),
    );

    expect(response.status).toBe(503);
    expect(await response.json()).toMatchObject({
      ok: false,
      error: { kind: "not_configured" },
      toolCalls: [],
      results: [],
    });
  });

  it("passes the trimmed question and history to the runner", async () => {
    const seen: RunAgentInput[] = [];
    const response = await handleAgentRequest(
      request({
        question: "  What is HBL?  ",
        history: [{ role: "user", content: "hello" }],
      }),
      dependencies({ seen }),
    );

    expect(response.status).toBe(200);
    expect(await response.json()).toEqual(SUCCESS);
    expect(seen).toHaveLength(1);
    expect(seen[0].question).toBe("What is HBL?");
    expect(seen[0].history).toEqual([{ role: "user", content: "hello" }]);
  });

  it("returns typed failure bodies with sensible statuses", async () => {
    const cases: Array<[string, number]> = [
      ["rate_limited", 429],
      ["timeout", 504],
      ["mcp_error", 502],
      ["model_error", 502],
      ["unknown_symbol", 502],
    ];

    for (const [kind, status] of cases) {
      const response = await handleAgentRequest(
        request({ question: "hello" }),
        dependencies({
          run: async () => ({
            ok: false,
            error: { kind, message: `${kind} happened` },
            toolCalls: [],
            results: [],
          }),
        }),
      );
      expect(response.status).toBe(status);
      expect(await response.json()).toEqual({
        ok: false,
        error: { kind, message: `${kind} happened` },
        toolCalls: [],
        results: [],
      });
    }
  });

  it("redacts the configured secrets if the runner throws unexpectedly", async () => {
    const response = await handleAgentRequest(
      request({ question: "hello" }),
      dependencies({
        config: {
          ok: true,
          config: { ...CONFIG, mcpAuthToken: "bearer-token" },
        },
        run: async () => {
          throw new Error(`unexpected failure with test-key and bearer-token`);
        },
      }),
    );

    expect(response.status).toBe(502);
    const body = await response.json();
    expect(body).toMatchObject({ ok: false, error: { kind: "mcp_error" } });
    expect(body.error.message).not.toContain("test-key");
    expect(body.error.message).not.toContain("bearer-token");
    expect(body.error.message).toContain("[redacted]");
  });

  it("maps typed error kinds to HTTP statuses", () => {
    expect(statusForKind("invalid_request")).toBe(400);
    expect(statusForKind("rate_limited")).toBe(429);
    expect(statusForKind("not_configured")).toBe(503);
    expect(statusForKind("timeout")).toBe(504);
    expect(statusForKind("mcp_error")).toBe(502);
  });
});
