import { existsSync, readFileSync } from "node:fs";
import path from "node:path";

export type HarnessName = "reliability" | "eval";
export type RunStatus = "passed" | "failed" | "skipped";
export type OverallStatus = "healthy" | "degraded" | "unknown";
export type HarnessState = "ok" | "missing" | "invalid";
export type ResolveSource = "env" | "repo-root" | "dashboard" | "explicit";

export interface RunSummary {
  total: number;
  passed: number;
  failed: number;
  skipped: number;
  passRate: number | null;
  failureKinds?: Record<string, number>;
}

export interface RunBase {
  runId: string;
  startedAt: string;
  finishedAt: string;
  durationMs: number;
  mode: string | null;
  summary: RunSummary;
}

export interface ReliabilityCase {
  id: string;
  tool: string;
  description: string;
  status: RunStatus;
  durationMs: number;
  error: string | null;
}

export type JsonObject = Record<string, unknown>;

export interface EvalPrompt {
  id: string;
  prompt: string;
  tool: string;
  expectedTool: string;
  actualTool: string | null;
  expectedArgs: JsonObject | null;
  actualArgs: JsonObject | null;
  status: RunStatus;
  failureKinds: string[];
  messages: string[];
  durationMs: number;
}

export interface ReliabilityRun extends RunBase {
  cases: ReliabilityCase[];
}

export interface EvalRun extends RunBase {
  model: string | null;
  requestBudget: number | null;
  prompts: EvalPrompt[];
}

export interface HarnessView<T extends RunBase> {
  harness: HarnessName;
  state: HarnessState;
  reason: string | null;
  path: string;
  runs: T[];
}

export interface ResultsView {
  resultsDir: string;
  resultsSource: ResolveSource;
  reliability: HarnessView<ReliabilityRun>;
  eval: HarnessView<EvalRun>;
}

export interface TrendPoint {
  runId: string;
  finishedAt: string;
  passRate: number | null;
  passed: number;
  failed: number;
  total: number;
}

export interface ResolveOptions {
  cwd?: string;
  env?: Record<string, string | undefined>;
}

export interface LoadOptions extends ResolveOptions {
  resultsDir?: string;
}

const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

export function resolveResultsDir(
  options: ResolveOptions = {},
): { dir: string; source: ResolveSource } {
  const cwd = options.cwd ?? process.cwd();
  const env = options.env ?? process.env;
  const override = env.DASHBOARD_RESULTS_DIR?.trim();

  if (override) {
    return { dir: path.resolve(cwd, override), source: "env" };
  }

  const repoRoot = path.resolve(cwd, "..", "results");
  if (existsSync(repoRoot)) {
    return { dir: repoRoot, source: "repo-root" };
  }

  const local = path.resolve(cwd, "results");
  if (existsSync(local)) {
    return { dir: local, source: "dashboard" };
  }

  return { dir: repoRoot, source: "repo-root" };
}

export function loadResults(options: LoadOptions = {}): ResultsView {
  const cwd = options.cwd ?? process.cwd();
  const resolved = options.resultsDir
    ? { dir: path.resolve(cwd, options.resultsDir), source: "explicit" as const }
    : resolveResultsDir(options);

  return {
    resultsDir: resolved.dir,
    resultsSource: resolved.source,
    reliability: loadHarness(
      resolved.dir,
      "reliability",
      normalizeReliabilityRun,
    ),
    eval: loadHarness(resolved.dir, "eval", normalizeEvalRun),
  };
}

function loadHarness<T extends RunBase>(
  dir: string,
  harness: HarnessName,
  normalize: (value: unknown, index: number) => T,
): HarnessView<T> {
  const file = path.join(dir, harness, "history.json");
  const base = { harness, path: file };

  if (!existsSync(file)) {
    return {
      ...base,
      state: "missing",
      reason: "History file not found.",
      runs: [],
    };
  }

  let raw: string;
  try {
    raw = readFileSync(file, "utf8");
  } catch (error) {
    return {
      ...base,
      state: "invalid",
      reason: `Could not read the history file (${errorCode(error)}).`,
      runs: [],
    };
  }

  let data: unknown;
  try {
    data = JSON.parse(raw);
  } catch {
    return {
      ...base,
      state: "invalid",
      reason: "File is not valid JSON.",
      runs: [],
    };
  }

  try {
    const runs = normalizeEnvelope(data, harness).map((run, index) =>
      normalize(run, index),
    );
    return { ...base, state: "ok", reason: null, runs };
  } catch (error) {
    return {
      ...base,
      state: "invalid",
      reason:
        error instanceof Error
          ? error.message
          : "Unrecognised history shape.",
      runs: [],
    };
  }
}

function normalizeEnvelope(data: unknown, harness: HarnessName): unknown[] {
  if (!isRecord(data)) {
    throw new Error("Expected a JSON object at the top level.");
  }
  if (data.schema_version !== 1) {
    throw new Error("Expected schema_version 1.");
  }
  if (data.harness !== harness) {
    throw new Error(
      `Expected harness "${harness}", found ${describeValue(data.harness)}.`,
    );
  }
  return requireArray(data.runs, 'The "runs" field');
}

function normalizeRunBase(value: unknown, index: number): RunBase {
  if (!isRecord(value)) {
    throw new Error(`Run ${index + 1} must be an object.`);
  }
  const label = `Run ${index + 1}`;
  const mode =
    value.mode === undefined || value.mode === null
      ? null
      : requireString(value.mode, `${label} "mode"`);

  return {
    runId: requireString(value.run_id, `${label} "run_id"`),
    startedAt: requireString(value.started_at, `${label} "started_at"`),
    finishedAt: requireString(value.finished_at, `${label} "finished_at"`),
    durationMs: requireNumber(value.duration_ms, `${label} "duration_ms"`),
    mode,
    summary: normalizeSummary(value.summary, label),
  };
}

function normalizeSummary(value: unknown, label: string): RunSummary {
  if (!isRecord(value)) {
    throw new Error(`${label} "summary" must be an object.`);
  }

  let failureKinds: Record<string, number> | undefined;
  if (value.failure_kinds !== undefined) {
    if (!isRecord(value.failure_kinds)) {
      throw new Error(
        `${label} "summary.failure_kinds" must be an object.`,
      );
    }
    failureKinds = {};
    for (const [kind, count] of Object.entries(value.failure_kinds)) {
      failureKinds[kind] = requireNumber(
        count,
        `${label} "summary.failure_kinds.${kind}"`,
      );
    }
  }

  return {
    total: requireNumber(value.total, `${label} "summary.total"`),
    passed: requireNumber(value.passed, `${label} "summary.passed"`),
    failed: requireNumber(value.failed, `${label} "summary.failed"`),
    skipped:
      value.skipped === undefined
        ? 0
        : requireNumber(value.skipped, `${label} "summary.skipped"`),
    passRate:
      value.pass_rate === undefined || value.pass_rate === null
        ? null
        : requireNumber(value.pass_rate, `${label} "summary.pass_rate"`),
    ...(failureKinds ? { failureKinds } : {}),
  };
}

function normalizeReliabilityRun(
  value: unknown,
  index: number,
): ReliabilityRun {
  const base = normalizeRunBase(value, index);
  const source = value as Record<string, unknown>;
  const cases = requireArray(
    source.cases,
    `Run ${index + 1} "cases"`,
  ).map((item, caseIndex) =>
    normalizeReliabilityCase(item, index, caseIndex),
  );

  return { ...base, cases };
}

function normalizeReliabilityCase(
  value: unknown,
  runIndex: number,
  caseIndex: number,
): ReliabilityCase {
  if (!isRecord(value)) {
    throw new Error(
      `Run ${runIndex + 1} case ${caseIndex + 1} must be an object.`,
    );
  }
  const label = `Run ${runIndex + 1} case ${caseIndex + 1}`;

  return {
    id: requireString(value.id, `${label} "id"`),
    tool: requireString(value.tool, `${label} "tool"`),
    description: requireString(value.description, `${label} "description"`),
    status: requireStatus(value.status, `${label} "status"`),
    durationMs: requireNumber(value.duration_ms, `${label} "duration_ms"`),
    error: normalizeError(value.error, `${label} "error"`),
  };
}

function normalizeEvalRun(value: unknown, index: number): EvalRun {
  const base = normalizeRunBase(value, index);
  const source = value as Record<string, unknown>;
  const prompts = requireArray(
    source.prompts,
    `Run ${index + 1} "prompts"`,
  ).map((item, promptIndex) =>
    normalizeEvalPrompt(item, index, promptIndex),
  );

  return {
    ...base,
    model:
      source.model === undefined || source.model === null
        ? null
        : requireString(source.model, `Run ${index + 1} "model"`),
    requestBudget:
      source.request_budget === undefined || source.request_budget === null
        ? null
        : requireNumber(
            source.request_budget,
            `Run ${index + 1} "request_budget"`,
          ),
    prompts,
  };
}

function normalizeEvalPrompt(
  value: unknown,
  runIndex: number,
  promptIndex: number,
): EvalPrompt {
  if (!isRecord(value)) {
    throw new Error(
      `Run ${runIndex + 1} prompt ${promptIndex + 1} must be an object.`,
    );
  }
  const label = `Run ${runIndex + 1} prompt ${promptIndex + 1}`;

  return {
    id: requireString(value.id, `${label} "id"`),
    prompt: requireString(value.prompt, `${label} "prompt"`),
    tool: requireString(value.tool, `${label} "tool"`),
    expectedTool: requireString(
      value.expected_tool,
      `${label} "expected_tool"`,
    ),
    actualTool:
      value.actual_tool === undefined || value.actual_tool === null
        ? null
        : requireString(value.actual_tool, `${label} "actual_tool"`),
    expectedArgs: normalizeArgs(value.expected_args, `${label} "expected_args"`),
    actualArgs: normalizeArgs(value.actual_args, `${label} "actual_args"`),
    status: requireStatus(value.status, `${label} "status"`),
    failureKinds: value.failure_kinds === undefined
      ? []
      : requireArray(value.failure_kinds, `${label} "failure_kinds"`).map(
          (kind, kindIndex) =>
            requireString(kind, `${label} failure_kinds[${kindIndex}]`),
        ),
    messages: value.messages === undefined
      ? []
      : requireArray(value.messages, `${label} "messages"`).map(
          (message, messageIndex) =>
            requireString(message, `${label} messages[${messageIndex}]`),
        ),
    durationMs: requireNumber(value.duration_ms, `${label} "duration_ms"`),
  };
}

function normalizeArgs(value: unknown, label: string): JsonObject | null {
  if (value === undefined || value === null) {
    return null;
  }
  if (!isRecord(value)) {
    throw new Error(`${label} must be an object or null.`);
  }
  return value;
}

function normalizeError(value: unknown, label: string): string | null {
  if (value === undefined || value === null) {
    return null;
  }
  if (typeof value === "string") {
    return value;
  }
  if (isRecord(value)) {
    const type = typeof value.type === "string" ? value.type : "";
    const message = typeof value.message === "string" ? value.message : "";
    const text = [type, message].filter(Boolean).join(": ");
    return text || "Unspecified error";
  }
  throw new Error(`${label} must be null, a string, or an object.`);
}

function requireArray(value: unknown, label: string): unknown[] {
  if (!Array.isArray(value)) {
    throw new Error(`${label} must be an array.`);
  }
  return value;
}

function requireString(value: unknown, label: string): string {
  if (typeof value !== "string") {
    throw new Error(`${label} must be a string.`);
  }
  return value;
}

function requireNumber(value: unknown, label: string): number {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw new Error(`${label} must be a finite number.`);
  }
  return value;
}

function requireStatus(value: unknown, label: string): RunStatus {
  if (value === "passed" || value === "failed" || value === "skipped") {
    return value;
  }
  throw new Error(`${label} must be "passed", "failed", or "skipped".`);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function describeValue(value: unknown): string {
  if (typeof value === "string") {
    return `"${value}"`;
  }
  if (value === undefined) {
    return "nothing";
  }
  return String(value);
}

function errorCode(error: unknown): string {
  if (isRecord(error) && typeof error.code === "string") {
    return error.code;
  }
  return "unknown error";
}

export function latestRun<T extends RunBase>(
  view: HarnessView<T>,
): T | null {
  return view.runs.length ? view.runs[view.runs.length - 1] : null;
}

export function recentRuns<T extends RunBase>(
  view: HarnessView<T>,
  limit = 8,
): T[] {
  if (!Number.isFinite(limit) || limit <= 0) {
    return [];
  }
  return view.runs.slice(-Math.floor(limit));
}

export function passRateTrend<T extends RunBase>(
  view: HarnessView<T>,
  limit = 8,
): TrendPoint[] {
  return recentRuns(view, limit).map((run) => ({
    runId: run.runId,
    finishedAt: run.finishedAt,
    passRate: run.summary.passRate,
    passed: run.summary.passed,
    failed: run.summary.failed,
    total: run.summary.total,
  }));
}

export function overallStatus(view: ResultsView): OverallStatus {
  const reliability = latestRun(view.reliability);
  const evalRun = latestRun(view.eval);
  if (!reliability || !evalRun) {
    return "unknown";
  }
  return reliability.summary.failed > 0 || evalRun.summary.failed > 0
    ? "degraded"
    : "healthy";
}

export function formatPassRate(rate: number | null): string {
  if (rate === null || !Number.isFinite(rate)) {
    return "—";
  }
  const percent = Math.round(rate * 1000) / 10;
  return `${percent}%`;
}

export function formatCount(value: number): string {
  if (!Number.isFinite(value)) {
    return "—";
  }
  return new Intl.NumberFormat("en-US").format(value);
}

export function formatDuration(ms: number): string {
  if (!Number.isFinite(ms) || ms < 0) {
    return "—";
  }
  if (ms < 1000) {
    return `${Math.round(ms)} ms`;
  }
  if (ms < 60000) {
    return `${trimZero(ms / 1000)} s`;
  }
  const minutes = Math.floor(ms / 60000);
  const seconds = Math.round((ms % 60000) / 1000);
  return seconds ? `${minutes}m ${seconds}s` : `${minutes}m`;
}

export function formatTimestamp(value: string): string {
  const date = parseDate(value);
  if (!date) {
    return value;
  }
  return `${date.getUTCDate()} ${MONTHS[date.getUTCMonth()]} ${date.getUTCFullYear()}, ${pad2(date.getUTCHours())}:${pad2(date.getUTCMinutes())} UTC`;
}

export function formatShortTimestamp(value: string): string {
  const date = parseDate(value);
  if (!date) {
    return value;
  }
  return `${pad2(date.getUTCDate())} ${MONTHS[date.getUTCMonth()]} ${pad2(date.getUTCHours())}:${pad2(date.getUTCMinutes())}`;
}

function parseDate(value: string): Date | null {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}

function pad2(value: number): string {
  return String(value).padStart(2, "0");
}

function trimZero(value: number): string {
  return value.toFixed(1).replace(/\.0$/, "");
}
