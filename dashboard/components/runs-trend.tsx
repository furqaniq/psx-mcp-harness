import type { TrendPoint } from "../lib/results";
import { formatPassRate, formatShortTimestamp } from "../lib/results";

function barHeight(point: TrendPoint): number {
  if (point.passRate === null) {
    return 18;
  }
  return Math.round(6 + point.passRate * 42);
}

function barTone(point: TrendPoint): "pass" | "fail" | "unknown" {
  if (point.passRate === null) {
    return "unknown";
  }
  return point.passRate >= 1 ? "pass" : "fail";
}

export function RunsTrend({
  label,
  points,
}: {
  label: string;
  points: TrendPoint[];
}) {
  if (!points.length) {
    return null;
  }

  const runWord = points.length === 1 ? "run" : "runs";

  return (
    <div className="trend">
      <div className="trend__head">
        <span className="trend__title">
          Last {points.length} {runWord}
        </span>
        <span className="trend__legend" aria-hidden="true">
          <span className="dot dot--ok" /> pass
          <span className="dot dot--bad" /> fail
        </span>
      </div>
      <ol className="trend__bars" aria-label={`${label} pass rate for the last ${points.length} ${runWord}`}>
        {points.map((point) => (
          <li
            key={point.runId}
            className={`trend__bar trend__bar--${barTone(point)}`}
            style={{ height: `${barHeight(point)}px` }}
            title={`${formatShortTimestamp(point.finishedAt)} — ${formatPassRate(point.passRate)} (${point.passed} of ${point.total} passed)`}
          >
            <span className="sr-only">
              {formatShortTimestamp(point.finishedAt)}:{" "}
              {formatPassRate(point.passRate)}, {point.passed} of{" "}
              {point.total} passed
            </span>
          </li>
        ))}
      </ol>
      <ul className="run-list">
        {points.map((point) => (
          <li key={point.runId}>
            <time dateTime={point.finishedAt}>
              {formatShortTimestamp(point.finishedAt)}
            </time>
            <span>
              {point.passed}/{point.total} · {formatPassRate(point.passRate)}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
