import type { OverallStatus, ResultsView } from "../lib/results";
import { formatCount, formatTimestamp, latestRun, overallStatus } from "../lib/results";
import { AppShell } from "./app-shell";
import { EvalSection, ReliabilitySection } from "./harness-sections";

const REPOSITORY_URL = "https://github.com/furqaniq/psx-mcp-harness";

function dotTone(status: OverallStatus): "ok" | "bad" | "neutral" {
  if (status === "healthy") {
    return "ok";
  }
  if (status === "degraded") {
    return "bad";
  }
  return "neutral";
}

function statusCopy(status: OverallStatus): string {
  if (status === "healthy") {
    return "Healthy";
  }
  if (status === "degraded") {
    return "Degraded";
  }
  return "Awaiting results";
}

function runCount(count: number): string {
  return `${formatCount(count)} ${count === 1 ? "run" : "runs"}`;
}

export function StatusDashboard({ view }: { view: ResultsView }) {
  const status = overallStatus(view);
  const reliabilityRun = latestRun(view.reliability);
  const evalRun = latestRun(view.eval);
  const totalRuns = view.reliability.runs.length + view.eval.runs.length;

  return (
    <AppShell
      active="status"
      topbarMeta={
        <span className="mono muted">
          {formatCount(totalRuns)} runs in history
        </span>
      }
      sideStatus={{ tone: dotTone(status), label: statusCopy(status) }}
      sideMeta="results/ · committed JSON"
    >
      <section className="masthead">
              <h1>How we know it works.</h1>
              <p className="lead">
                Two independent harnesses cover two different failure classes: a
                fixture-backed reliability suite catches broken scrapers, and a
                tool-use eval catches wrong tool selection. Both read committed
                results JSON — no database, and no secret-bearing request from
                the browser.
              </p>

              <div className="masthead__status">
                <span
                  className={`pill pill--${status}`}
                  aria-label={`Overall status: ${status}`}
                >
                  <span
                    className={`dot dot--${dotTone(status)}`}
                    aria-hidden="true"
                  />
                  {status}
                </span>
                <span className="masthead__stamp">
                  Read from committed results · rebuilt with the history
                </span>
              </div>

              <div className="masthead__meta">
                <span>
                  Reliability <b>{runCount(view.reliability.runs.length)}</b>
                </span>
                <span>
                  Tool-use eval <b>{runCount(view.eval.runs.length)}</b>
                </span>
                <span>
                  Latest reliability{" "}
                  <b>
                    {reliabilityRun ? (
                      <time dateTime={reliabilityRun.finishedAt}>
                        {formatTimestamp(reliabilityRun.finishedAt)}
                      </time>
                    ) : (
                      "—"
                    )}
                  </b>
                </span>
                <span>
                  Latest eval{" "}
                  <b>
                    {evalRun ? (
                      <time dateTime={evalRun.finishedAt}>
                        {formatTimestamp(evalRun.finishedAt)}
                      </time>
                    ) : (
                      "—"
                    )}
                  </b>
                </span>
              </div>
            </section>

            <ReliabilitySection view={view.reliability} />
            <EvalSection view={view.eval} />

            <footer className="disclaimer">
              <p>
                PSX MCP Harness returns delayed, best-effort data scraped from
                public sources. Data may be delayed by approximately five
                minutes. This page is not investment advice, and no figure here
                should be used to place a trade without independent
                verification.
              </p>
              <p>
                Not affiliated with, endorsed by, or licensed by the Pakistan
                Stock Exchange (PSX). See the{" "}
                <a href={`${REPOSITORY_URL}/blob/main/docs/source-policy.md`}>
                  source and attribution policy
                </a>
                .
              </p>
      </footer>
    </AppShell>
  );
}
