import type { ReactNode } from "react";
import type {
  EvalRun,
  HarnessState,
  HarnessView,
  ReliabilityRun,
  RunBase,
} from "../lib/results";
import {
  formatCount,
  formatDuration,
  formatPassRate,
  formatTimestamp,
  latestRun,
  passRateTrend,
} from "../lib/results";
import { EvalCaseTable, ReliabilityCaseTable } from "./case-tables";
import { RunsTrend } from "./runs-trend";

function SectionHead({
  id,
  title,
  note,
}: {
  id: string;
  title: string;
  note: string;
}) {
  return (
    <div className="section__head">
      <h2 id={id}>{title}</h2>
      <span className="note">{note}</span>
    </div>
  );
}

function Metrics({ run, children }: { run: RunBase; children?: ReactNode }) {
  return (
    <dl className="metrics">
      <div className="metric metric--lead">
        <dt>Pass rate</dt>
        <dd>
          <span className="metric__num">
            {formatPassRate(run.summary.passRate)}
          </span>
          <span className="metric__sub">
            {formatCount(run.summary.passed)} passed ·{" "}
            {formatCount(run.summary.failed)} failed
          </span>
        </dd>
      </div>
      <div className="metric">
        <dt>Total</dt>
        <dd className="metric__num">{formatCount(run.summary.total)}</dd>
      </div>
      {run.summary.skipped > 0 ? (
        <div className="metric">
          <dt>Skipped</dt>
          <dd className="metric__num">
            {formatCount(run.summary.skipped)}
          </dd>
        </div>
      ) : null}
      <div className="metric">
        <dt>Finished</dt>
        <dd className="metric__time">
          <time dateTime={run.finishedAt}>
            {formatTimestamp(run.finishedAt)}
          </time>
        </dd>
      </div>
      <div className="metric">
        <dt>Duration</dt>
        <dd className="metric__num metric__num--small">
          {formatDuration(run.durationMs)}
        </dd>
      </div>
      <div className="metric">
        <dt>Mode</dt>
        <dd className="metric__text">{run.mode ?? "—"}</dd>
      </div>
      {children}
    </dl>
  );
}

function EmptyState({
  label,
  harness,
  state,
  reason,
  filePath,
}: {
  label: string;
  harness: "reliability" | "eval";
  state: HarnessState;
  reason: string | null;
  filePath: string;
}) {
  const title =
    state === "invalid"
      ? `${label} results are unreadable`
      : `No ${label.toLowerCase()} results yet`;
  const message =
    state === "ok"
      ? "The history file has no completed runs."
      : (reason ?? "The history file could not be read.");
  const command =
    harness === "reliability"
      ? "uv run pytest -m reliability --reliability-results results/reliability/history.json"
      : "uv run psx-eval --results results/eval/history.json";
  const note =
    harness === "reliability"
      ? "Plain uv run pytest never writes this file; the reliability run does."
      : "The eval history is written on the first real run.";

  return (
    <div className="empty" role="status">
      <p className="empty__title">{title}</p>
      <p className="empty__reason">{message}</p>
      <dl className="empty__meta">
        <div>
          <dt>Expected file</dt>
          <dd className="mono">{filePath}</dd>
        </div>
        <div>
          <dt>Regenerate</dt>
          <dd>
            <code>{command}</code>
          </dd>
        </div>
      </dl>
      <p className="empty__note">{note}</p>
    </div>
  );
}

export function ReliabilitySection({
  view,
}: {
  view: HarnessView<ReliabilityRun>;
}) {
  const run = latestRun(view);

  return (
    <section className="section" aria-labelledby="reliability-h">
      <SectionHead
        id="reliability-h"
        title="Reliability"
        note="fixture suite · pytest · every push"
      />
      {run ? (
        <>
          <Metrics run={run} />
          <RunsTrend
            label="Reliability"
            points={passRateTrend(view)}
          />
          <details className="cases">
            <summary>
              <span className="cases__title">Case results</span>
              <span className="cases__note">
                {run.summary.failed > 0
                  ? `${formatCount(run.summary.failed)} failing`
                  : "all passed"}{" "}
                · {formatCount(run.cases.length)} cases
              </span>
            </summary>
            <ReliabilityCaseTable cases={run.cases} />
          </details>
        </>
      ) : (
        <EmptyState
          label="Reliability"
          harness="reliability"
          state={view.state}
          reason={view.reason}
          filePath={view.path}
        />
      )}
    </section>
  );
}

export function EvalSection({ view }: { view: HarnessView<EvalRun> }) {
  const run = latestRun(view);

  return (
    <section className="section" aria-labelledby="eval-h">
      <SectionHead
        id="eval-h"
        title="Tool-use eval"
        note="Gemini · in-memory MCP client"
      />
      {run ? (
        <>
          <Metrics run={run}>
            <div className="metric">
              <dt>Model</dt>
              <dd className="metric__text">{run.model ?? "—"}</dd>
            </div>
            {run.requestBudget !== null ? (
              <div className="metric">
                <dt>Request budget</dt>
                <dd className="metric__num metric__num--small">
                  {formatCount(run.requestBudget)}
                </dd>
              </div>
            ) : null}
          </Metrics>
          <RunsTrend label="Tool-use eval" points={passRateTrend(view)} />
          <details className="cases">
            <summary>
              <span className="cases__title">Prompt results</span>
              <span className="cases__note">
                {run.summary.failed > 0
                  ? `${formatCount(run.summary.failed)} failing`
                  : "all passed"}{" "}
                · {formatCount(run.prompts.length)} prompts
              </span>
            </summary>
            <EvalCaseTable prompts={run.prompts} />
          </details>
        </>
      ) : (
        <EmptyState
          label="Eval"
          harness="eval"
          state={view.state}
          reason={view.reason}
          filePath={view.path}
        />
      )}
    </section>
  );
}
