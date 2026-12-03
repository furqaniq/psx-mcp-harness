import type {
  EvalPrompt,
  ReliabilityCase,
  RunStatus,
} from "../lib/results";
import { formatCount, formatDuration } from "../lib/results";

function StatusBadge({ status }: { status: RunStatus }) {
  const tone =
    status === "passed" ? "ok" : status === "failed" ? "bad" : "neutral";
  return (
    <span className={`state state--${status}`}>
      <span className={`dot dot--${tone}`} aria-hidden="true" />
      {status}
    </span>
  );
}

function truncate(value: string, limit: number): string {
  return value.length > limit ? `${value.slice(0, limit - 1)}…` : value;
}

export function ReliabilityCaseTable({ cases }: { cases: ReliabilityCase[] }) {
  return (
    <div className="table-scroll">
      <table className="ledger ledger--cases">
        <caption className="sr-only">
          Reliability case results for the latest run
        </caption>
        <thead>
          <tr>
            <th scope="col">Case</th>
            <th scope="col">Tool</th>
            <th scope="col">Status</th>
            <th scope="col" className="num">
              Duration
            </th>
            <th scope="col">Error</th>
          </tr>
        </thead>
        <tbody>
          {cases.map((item) => (
            <tr key={item.id} className={item.status === "failed" ? "is-failed" : undefined}>
              <td className="suite">
                {item.id}
                <span>{item.description}</span>
              </td>
              <td className="mono cell-tool">{item.tool}</td>
              <td>
                <StatusBadge status={item.status} />
              </td>
              <td className="num">{formatDuration(item.durationMs)}</td>
              <td className="cell-message">
                {item.error ? (
                  <span title={item.error}>{truncate(item.error, 180)}</span>
                ) : (
                  "—"
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function promptPreview(messages: string[]): string {
  if (!messages.length) {
    return "—";
  }
  return truncate(messages.join(" "), 220);
}

export function EvalCaseTable({ prompts }: { prompts: EvalPrompt[] }) {
  return (
    <div className="table-scroll">
      <table className="ledger ledger--cases">
        <caption className="sr-only">
          Tool-use eval prompt results for the latest run
        </caption>
        <thead>
          <tr>
            <th scope="col">Prompt</th>
            <th scope="col">Expected</th>
            <th scope="col">Actual</th>
            <th scope="col">Status</th>
            <th scope="col">Failure kinds</th>
            <th scope="col">Messages</th>
            <th scope="col" className="num">
              Duration
            </th>
          </tr>
        </thead>
        <tbody>
          {prompts.map((item) => {
            const wrongTool =
              item.actualTool !== null && item.actualTool !== item.expectedTool;
            return (
              <tr
                key={item.id}
                className={item.status === "failed" ? "is-failed" : undefined}
              >
                <td className="suite">
                  {item.id}
                  <span>{item.prompt}</span>
                </td>
                <td className="mono cell-tool">{item.expectedTool}</td>
                <td className={`mono cell-tool${wrongTool ? " text-bad" : ""}`}>
                  {item.actualTool ?? "—"}
                </td>
                <td>
                  <StatusBadge status={item.status} />
                </td>
                <td className="mono cell-kinds">
                  {item.failureKinds.length
                    ? item.failureKinds.join(", ")
                    : "—"}
                </td>
                <td className="cell-message">
                  <span title={item.messages.join("\n")}>
                    {promptPreview(item.messages)}
                  </span>
                </td>
                <td className="num">{formatDuration(item.durationMs)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="cases__count">
        {formatCount(prompts.length)} prompts in this run
      </p>
    </div>
  );
}
