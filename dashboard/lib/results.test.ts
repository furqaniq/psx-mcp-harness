import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import {
  formatCount,
  formatDuration,
  formatPassRate,
  formatShortTimestamp,
  formatTimestamp,
  latestRun,
  loadResults,
  overallStatus,
  passRateTrend,
  recentRuns,
  resolveResultsDir,
} from "./results";

const tempDirs: string[] = [];

function makeTempDir(): string {
  const dir = mkdtempSync(path.join(tmpdir(), "psx-dashboard-"));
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

function reliabilityCase(id: string, status = "passed") {
  return {
    id,
    tool: "get_quote",
    description: `${id} description`,
    status,
    duration_ms: 12,
    error: null,
  };
}

function reliabilityRun({
  runId = "run-1",
  finishedAt = "2026-12-01T10:00:05Z",
  cases = [reliabilityCase("quote.schema")],
  passRate,
}: {
  runId?: string;
  finishedAt?: string;
  cases?: unknown[];
  passRate?: number | null;
} = {}) {
  const passed = cases.filter(
    (item) => (item as { status?: string }).status === "passed",
  ).length;
  const failed = cases.length - passed;
  return {
    schema_version: 1,
    harness: "reliability",
    run_id: runId,
    started_at: "2026-12-01T10:00:00Z",
    finished_at: finishedAt,
    duration_ms: 5000,
    mode: "fixture",
    environment: {
      python: "3.14.4",
      platform: "linux-x86_64",
      package_version: "0.1.0",
      git_sha: "abc1234",
      git_dirty: false,
      ci: true,
    },
    summary: {
      total: cases.length,
      passed,
      failed,
      skipped: 0,
      pass_rate: passRate === undefined ? (cases.length ? passed / cases.length : null) : passRate,
    },
    cases,
  };
}

function evalPrompt(
  id: string,
  status = "passed",
  failureKinds: string[] = [],
) {
  return {
    id,
    tool: "get_quote",
    prompt: `Prompt for ${id}`,
    expected_tool: "get_quote",
    actual_tool: failureKinds.includes("wrong_tool") ? "search_symbol" : "get_quote",
    expected_args: { symbol: "OGDC" },
    actual_args: failureKinds.includes("wrong_tool")
      ? { query: "OGDC" }
      : { symbol: "OGDC" },
    status,
    failure_kinds: failureKinds,
    messages:
      status === "failed" ? [`Failure reason for ${id}`] : [],
    duration_ms: 1200,
  };
}

function evalRun({
  runId = "eval-1",
  finishedAt = "2026-12-02T18:21:41Z",
  prompts = [evalPrompt("quote.ogdc")],
}: {
  runId?: string;
  finishedAt?: string;
  prompts?: unknown[];
} = {}) {
  const normalized = prompts as Array<{ status: string; failure_kinds: string[] }>;
  const passed = normalized.filter((item) => item.status === "passed").length;
  const failed = normalized.length - passed;
  const failureKinds = {
    wrong_tool: 0,
    missing_arg: 0,
    mismatched_value: 0,
    unexpected_arg: 0,
    model_error: 0,
  };
  for (const prompt of normalized) {
    for (const kind of prompt.failure_kinds) {
      if (kind in failureKinds) {
        failureKinds[kind as keyof typeof failureKinds] += 1;
      }
    }
  }
  return {
    schema_version: 1,
    harness: "eval",
    run_id: runId,
    started_at: "2026-12-02T18:19:51Z",
    finished_at: finishedAt,
    duration_ms: 109806,
    model: "gemini-3.5-flash-lite",
    request_budget: 10,
    environment: {
      python: "3.14.4",
      platform: "linux-x86_64",
      package_version: "0.1.0",
      git_sha: "abc1234",
      git_dirty: false,
      ci: true,
    },
    summary: {
      total: prompts.length,
      passed,
      failed,
      skipped: 0,
      pass_rate: prompts.length ? passed / prompts.length : null,
      failure_kinds: failureKinds,
    },
    prompts,
  };
}

function envelope(harness: "reliability" | "eval", runs: unknown[]) {
  return {
    schema_version: 1,
    harness,
    updated_at: "2026-12-02T18:21:41Z",
    runs,
  };
}

describe("loadResults", () => {
  it("parses valid reliability and eval histories and derives helpers", () => {
    const dir = makeTempDir();
    writeHistory(
      dir,
      "reliability",
      envelope("reliability", [
        reliabilityRun({ runId: "run-1" }),
        reliabilityRun({
          runId: "run-2",
          finishedAt: "2026-12-02T10:00:05Z",
          cases: [
            reliabilityCase("quote.schema"),
            reliabilityCase("quote.sanity", "failed"),
          ],
        }),
      ]),
    );
    writeHistory(dir, "eval", envelope("eval", [evalRun()]));

    const view = loadResults({ resultsDir: dir });

    expect(view.reliability.state).toBe("ok");
    expect(view.eval.state).toBe("ok");
    expect(view.reliability.runs).toHaveLength(2);
    expect(latestRun(view.reliability)?.runId).toBe("run-2");
    expect(recentRuns(view.reliability)).toHaveLength(2);
    expect(passRateTrend(view.reliability).map((point) => point.passRate)).toEqual([
      1,
      0.5,
    ]);
    expect(overallStatus(view)).toBe("degraded");
    expect(formatPassRate(latestRun(view.reliability)?.summary.passRate ?? null)).toBe(
      "50%",
    );
  });

  it("reports a missing file as a supported empty state", () => {
    const dir = makeTempDir();
    const view = loadResults({ resultsDir: dir });

    expect(view.reliability.state).toBe("missing");
    expect(view.reliability.runs).toEqual([]);
    expect(view.reliability.reason).toMatch(/not found/i);
    expect(view.reliability.path).toBe(
      path.join(dir, "reliability", "history.json"),
    );
    expect(view.eval.state).toBe("missing");
    expect(overallStatus(view)).toBe("unknown");
  });

  it("reports malformed JSON without throwing", () => {
    const dir = makeTempDir();
    writeHistory(dir, "reliability", "{ not valid json");
    writeHistory(dir, "eval", envelope("eval", [evalRun()]));

    const view = loadResults({ resultsDir: dir });

    expect(view.reliability.state).toBe("invalid");
    expect(view.reliability.runs).toEqual([]);
    expect(view.reliability.reason).toMatch(/json/i);
    expect(overallStatus(view)).toBe("unknown");
  });

  it("rejects a history written for the wrong harness", () => {
    const dir = makeTempDir();
    writeHistory(dir, "reliability", envelope("eval", [evalRun()]));

    const view = loadResults({ resultsDir: dir });

    expect(view.reliability.state).toBe("invalid");
    expect(view.reliability.reason).toMatch(/harness/i);
  });

  it("rejects an unsupported schema version", () => {
    const dir = makeTempDir();
    writeHistory(dir, "reliability", {
      ...envelope("reliability", [reliabilityRun()]),
      schema_version: 2,
    });

    const view = loadResults({ resultsDir: dir });

    expect(view.reliability.state).toBe("invalid");
    expect(view.reliability.reason).toMatch(/schema_version/i);
  });

  it("rejects a run with a missing summary", () => {
    const dir = makeTempDir();
    const broken = reliabilityRun();
    delete (broken as { summary?: unknown }).summary;
    writeHistory(dir, "reliability", envelope("reliability", [broken]));

    const view = loadResults({ resultsDir: dir });

    expect(view.reliability.state).toBe("invalid");
    expect(view.reliability.reason).toMatch(/summary/i);
  });

  it("treats a history with zero runs as usable but empty", () => {
    const dir = makeTempDir();
    writeHistory(dir, "reliability", envelope("reliability", []));
    writeHistory(dir, "eval", envelope("eval", []));

    const view = loadResults({ resultsDir: dir });

    expect(view.reliability.state).toBe("ok");
    expect(view.reliability.runs).toEqual([]);
    expect(latestRun(view.reliability)).toBeNull();
    expect(passRateTrend(view.reliability)).toEqual([]);
    expect(overallStatus(view)).toBe("unknown");
  });

  it("treats a single run as a valid one-point trend", () => {
    const dir = makeTempDir();
    writeHistory(dir, "reliability", envelope("reliability", [reliabilityRun()]));
    writeHistory(dir, "eval", envelope("eval", [evalRun()]));

    const view = loadResults({ resultsDir: dir });

    expect(passRateTrend(view.reliability)).toHaveLength(1);
    expect(passRateTrend(view.eval)).toHaveLength(1);
    expect(overallStatus(view)).toBe("healthy");
  });

  it("caps the trend at the requested number of newest runs", () => {
    const dir = makeTempDir();
    const runs = Array.from({ length: 10 }, (_, index) =>
      reliabilityRun({
        runId: `run-${index + 1}`,
        finishedAt: `2026-12-${String(index + 1).padStart(2, "0")}T10:00:05Z`,
      }),
    );
    writeHistory(dir, "reliability", envelope("reliability", runs));

    const view = loadResults({ resultsDir: dir });
    const recent = recentRuns(view.reliability, 8);

    expect(recent).toHaveLength(8);
    expect(recent[0].runId).toBe("run-3");
    expect(recent[7].runId).toBe("run-10");
    expect(passRateTrend(view.reliability, 8)).toHaveLength(8);
  });

  it("preserves a null pass rate without dividing by zero", () => {
    const dir = makeTempDir();
    writeHistory(
      dir,
      "reliability",
      envelope("reliability", [
        reliabilityRun({ cases: [reliabilityCase("a"), reliabilityCase("b", "failed")], passRate: null }),
      ]),
    );
    writeHistory(dir, "eval", envelope("eval", [evalRun()]));

    const view = loadResults({ resultsDir: dir });
    const point = passRateTrend(view.reliability)[0];

    expect(point.passRate).toBeNull();
    expect(formatPassRate(point.passRate)).toBe("—");
    expect(Number.isNaN(point.passRate)).toBe(false);
  });

  it("preserves eval failure kinds and error detail", () => {
    const dir = makeTempDir();
    const failedPrompt = evalPrompt("quote.mcb", "failed", [
      "wrong_tool",
      "missing_arg",
      "unexpected_arg",
    ]);
    writeHistory(
      dir,
      "eval",
      envelope("eval", [evalRun({ prompts: [evalPrompt("quote.ogdc"), failedPrompt] })]),
    );
    writeHistory(
      dir,
      "reliability",
      envelope("reliability", [
        reliabilityRun({
          cases: [
            {
              ...reliabilityCase("quote.broken", "failed"),
              error: { type: "AssertionError", message: "bad value", where: "quote" },
            },
          ],
        }),
      ]),
    );

    const view = loadResults({ resultsDir: dir });

    expect(view.eval.runs[0].prompts[1].failureKinds).toEqual([
      "wrong_tool",
      "missing_arg",
      "unexpected_arg",
    ]);
    expect(view.eval.runs[0].summary.failureKinds).toMatchObject({
      wrong_tool: 1,
      missing_arg: 1,
    });
    expect(view.reliability.runs[0].cases[0].error).toBe(
      "AssertionError: bad value",
    );
  });
});

describe("resolveResultsDir", () => {
  it("honours a relative DASHBOARD_RESULTS_DIR override", () => {
    const resolved = resolveResultsDir({
      cwd: "/tmp/example/dashboard",
      env: { DASHBOARD_RESULTS_DIR: "custom-results" },
    });

    expect(resolved).toEqual({
      dir: "/tmp/example/dashboard/custom-results",
      source: "env",
    });
  });

  it("prefers the repo-root results directory over a local copy", () => {
    const root = makeTempDir();
    const dashboard = path.join(root, "dashboard");
    mkdirSync(path.join(root, "results"), { recursive: true });
    mkdirSync(path.join(dashboard, "results"), { recursive: true });

    expect(resolveResultsDir({ cwd: dashboard, env: {} })).toEqual({
      dir: path.join(root, "results"),
      source: "repo-root",
    });
  });

  it("falls back to a local dashboard results directory", () => {
    const dashboard = makeTempDir();
    mkdirSync(path.join(dashboard, "results"), { recursive: true });

    expect(resolveResultsDir({ cwd: dashboard, env: {} })).toEqual({
      dir: path.join(dashboard, "results"),
      source: "dashboard",
    });
  });

  it("returns the repo-root path even when no results directory exists", () => {
    const dashboard = makeTempDir();

    expect(resolveResultsDir({ cwd: dashboard, env: {} })).toEqual({
      dir: path.resolve(dashboard, "..", "results"),
      source: "repo-root",
    });
  });
});

describe("format helpers", () => {
  it("formats pass rates without inventing precision", () => {
    expect(formatPassRate(null)).toBe("—");
    expect(formatPassRate(1)).toBe("100%");
    expect(formatPassRate(0.9)).toBe("90%");
    expect(formatPassRate(0.964)).toBe("96.4%");
  });

  it("formats counts and durations", () => {
    expect(formatCount(0)).toBe("0");
    expect(formatCount(1234)).toBe("1,234");
    expect(formatDuration(0)).toBe("0 ms");
    expect(formatDuration(999)).toBe("999 ms");
    expect(formatDuration(1500)).toBe("1.5 s");
    expect(formatDuration(61000)).toBe("1m 1s");
    expect(formatDuration(Number.NaN)).toBe("—");
  });

  it("formats timestamps in UTC and leaves bad input visible", () => {
    expect(formatTimestamp("2026-12-02T22:58:24.404837Z")).toBe(
      "2 Dec 2026, 22:58 UTC",
    );
    expect(formatShortTimestamp("2026-12-02T22:58:24.404837Z")).toBe(
      "02 Dec 22:58",
    );
    expect(formatTimestamp("not-a-date")).toBe("not-a-date");
  });
});
