import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it } from "vitest";
import { StatusDashboard } from "../components/status-dashboard";
import { loadResults } from "./results";

const tempDirs: string[] = [];

function makeTempDir(): string {
  const dir = mkdtempSync(path.join(tmpdir(), "psx-dashboard-render-"));
  tempDirs.push(dir);
  return dir;
}

afterEach(() => {
  for (const dir of tempDirs.splice(0)) {
    rmSync(dir, { recursive: true, force: true });
  }
});

function writeHistory(
  dir: string,
  harness: "reliability" | "eval",
  content: unknown,
): void {
  const target = path.join(dir, harness);
  mkdirSync(target, { recursive: true });
  writeFileSync(
    path.join(target, "history.json"),
    typeof content === "string" ? content : JSON.stringify(content),
  );
}

function reliabilityHistory() {
  const cases = Array.from({ length: 17 }, (_, index) => ({
    id: index === 0 ? "quote.schema" : `case.${index}`,
    tool: "get_quote",
    description: `Reliability case ${index}`,
    status: "passed",
    duration_ms: 10 + index,
    error: null,
  }));
  return {
    schema_version: 1,
    harness: "reliability",
    updated_at: "2026-12-02T22:58:24Z",
    runs: [
      {
        schema_version: 1,
        harness: "reliability",
        run_id: "run-reliability",
        started_at: "2026-12-02T22:58:20Z",
        finished_at: "2026-12-02T22:58:24Z",
        duration_ms: 4000,
        mode: "fixture",
        environment: {},
        summary: {
          total: 17,
          passed: 17,
          failed: 0,
          skipped: 0,
          pass_rate: 1,
        },
        cases,
      },
    ],
  };
}

function evalHistory() {
  const prompts = Array.from({ length: 10 }, (_, index) => {
    const failed = index === 9;
    return {
      id: failed ? "quote.mcb" : `prompt.${index}`,
      tool: "get_quote",
      prompt: failed
        ? "What is MCB's current share price?"
        : `Eval prompt ${index}`,
      expected_tool: "get_quote",
      actual_tool: failed ? "search_symbol" : "get_quote",
      expected_args: { symbol: "MCB" },
      actual_args: failed ? { query: "MCB" } : { symbol: "MCB" },
      status: failed ? "failed" : "passed",
      failure_kinds: failed ? ["wrong_tool"] : [],
      messages: failed ? ["Failure reason for quote.mcb"] : [],
      duration_ms: 1000 + index,
    };
  });
  return {
    schema_version: 1,
    harness: "eval",
    updated_at: "2026-12-02T18:21:41Z",
    runs: [
      {
        schema_version: 1,
        harness: "eval",
        run_id: "run-eval",
        started_at: "2026-12-02T18:19:51Z",
        finished_at: "2026-12-02T18:21:41Z",
        duration_ms: 109806,
        model: "gemini-3.5-flash-lite",
        request_budget: 10,
        environment: {},
        summary: {
          total: 10,
          passed: 9,
          failed: 1,
          skipped: 0,
          pass_rate: 0.9,
          failure_kinds: {
            wrong_tool: 1,
            missing_arg: 0,
            mismatched_value: 0,
            unexpected_arg: 0,
            model_error: 0,
          },
        },
        prompts,
      },
    ],
  };
}

describe("StatusDashboard", () => {
  it("renders a supported empty state when both histories are missing", () => {
    const dir = makeTempDir();
    const view = loadResults({ resultsDir: dir });

    const html = renderToStaticMarkup(<StatusDashboard view={view} />);

    expect(html).toContain("No reliability results yet");
    expect(html).toContain("No eval results yet");
    expect(html).toContain(path.join(dir, "reliability", "history.json"));
    expect(html).toContain(
      "uv run pytest -m reliability --reliability-results results/reliability/history.json",
    );
    expect(html).toContain("uv run psx-eval --results results/eval/history.json");
    expect(html).toContain("unknown");
  });

  it("renders an unreadable eval state without hiding reliability", () => {
    const dir = makeTempDir();
    writeHistory(dir, "reliability", reliabilityHistory());
    writeHistory(dir, "eval", "{ broken");

    const view = loadResults({ resultsDir: dir });
    const html = renderToStaticMarkup(<StatusDashboard view={view} />);

    expect(html).toContain("Eval results are unreadable");
    expect(html).toContain("100%");
    expect(html).toContain("quote.schema");
  });

  it("renders latest counts, trend, and case rows for a populated view", () => {
    const dir = makeTempDir();
    writeHistory(dir, "reliability", reliabilityHistory());
    writeHistory(dir, "eval", evalHistory());

    const view = loadResults({ resultsDir: dir });
    const html = renderToStaticMarkup(<StatusDashboard view={view} />);

    expect(html).toContain("Reliability");
    expect(html).toContain("Tool-use eval");
    expect(html).toContain("100%");
    expect(html).toContain("90%");
    expect(html).toContain("17 passed · 0 failed");
    expect(html).toContain("9 passed · 1 failed");
    expect(html).toContain("quote.schema");
    expect(html).toContain("quote.mcb");
    expect(html).toContain("wrong_tool");
    expect(html).toContain("Failure reason for quote.mcb");
    expect(html).toContain("gemini-3.5-flash-lite");
    expect(html).toContain("degraded");
    expect(html).toContain("Not affiliated");
  });
});
