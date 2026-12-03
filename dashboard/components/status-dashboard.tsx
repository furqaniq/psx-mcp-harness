import type { OverallStatus, ResultsView } from "../lib/results";
import { formatCount, formatTimestamp, latestRun, overallStatus } from "../lib/results";
import { EvalSection, ReliabilitySection } from "./harness-sections";
import { ThemeToggle } from "./theme-toggle";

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
    <>
      <a className="skip" href="#main">
        Skip to content
      </a>
      <div className="app">
        <aside className="sidebar">
          <div className="brand">
            <span className="mark" aria-hidden="true">
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="#f2ede3"
                strokeWidth="1.8"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <polyline points="3.5,17 9,11 13,14 20.5,6" />
                <circle cx="20.5" cy="6" r="1.4" fill="#f2ede3" stroke="none" />
              </svg>
            </span>
            <span className="brand__text">
              <strong>PSX MCP Harness</strong>
              <span>market data, observed</span>
            </span>
          </div>

          <nav className="nav" aria-label="Primary">
            <a href="/" aria-current="page">
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.6"
                aria-hidden="true"
              >
                <rect x="3.5" y="3.5" width="7" height="7" rx="1" />
                <rect x="13.5" y="3.5" width="7" height="7" rx="1" />
                <rect x="3.5" y="13.5" width="7" height="7" rx="1" />
                <rect x="13.5" y="13.5" width="7" height="7" rx="1" />
              </svg>
              <span>Status</span>
            </a>
            <span className="nav__soon" aria-disabled="true">
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.6"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <rect x="3" y="4.5" width="18" height="15" rx="2" />
                <path d="M7 9.5l3 2.5-3 2.5M12.5 15h4" />
              </svg>
              <span>PSX Agent</span>
              <em>coming next</em>
            </span>
          </nav>

          <div className="side-foot">
            <div className="status-row">
              <span className={`dot dot--${dotTone(status)}`} aria-hidden="true" />
              <span>{statusCopy(status)}</span>
            </div>
            <div className="side-meta">results/ · committed JSON</div>
            <a className="side-link" href={REPOSITORY_URL}>
              Repository
            </a>
          </div>
        </aside>

        <div className="main">
          <header className="topbar">
            <div className="topbar__title">
              <span>PSX MCP Harness</span>
              <span className="crumb-sep">/</span>
              <span className="here">Status</span>
            </div>
            <div className="topbar__meta">
              <span className="mono muted">
                {formatCount(totalRuns)} runs in history
              </span>
              <ThemeToggle />
            </div>
          </header>

          <main className="content" id="main">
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
          </main>
        </div>
      </div>
    </>
  );
}
