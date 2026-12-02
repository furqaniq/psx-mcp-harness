"""Pytest hooks that collect harness cases and write results JSON.

The hooks are thin and optional: ``conftest.py`` at the repository root
delegates to them, and they write nothing unless a results path is set. In
fixture mode they collect ``reliability`` cases and read
``--reliability-results`` / ``PSX_RELIABILITY_RESULTS``; in live mode they
collect ``live`` cases and read ``--live-results`` / ``PSX_LIVE_RESULTS``. The
environment variables exist because CI runners can reject a conftest-declared
CLI option during early argument parsing; either path works. A failed run still
writes because collection happens in ``pytest_sessionfinish``.
"""

import os
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import pytest
from _pytest.reports import TestReport

from psx_mcp.harness.results import (
    CaseError,
    CaseResult,
    ResultsHistoryError,
    RunRecord,
    capture_environment,
    make_run_id,
    record_run,
    summarize,
)

RELIABILITY_MARKER = "reliability"
LIVE_MARKER = "live"
REQUIRED_MARKER_KWARGS = ("tool", "case", "description")
RELIABILITY_RESULTS_OPTION = "--reliability-results"
RELIABILITY_RESULTS_ENV = "PSX_RELIABILITY_RESULTS"
LIVE_RESULTS_OPTION = "--live-results"
LIVE_RESULTS_ENV = "PSX_LIVE_RESULTS"


@dataclass
class _SessionState:
    started_at: datetime
    mode: Literal["fixture", "live"]
    case_nodeids: set[str] = field(default_factory=set)
    reports: dict[str, list[TestReport]] = field(default_factory=dict)


_STATE: _SessionState | None = None


def marker_for_mode(mode: Literal["fixture", "live"]) -> str:
    """Return the case marker collected for the active harness."""
    return LIVE_MARKER if mode == "live" else RELIABILITY_MARKER


def detect_mode(mark_expression: str | None) -> Literal["fixture", "live"]:
    """Return ``live`` only when ``-m`` selects live tests without excluding them."""
    if not mark_expression:
        return "fixture"
    compact = re.sub(r"[\s()]", "", mark_expression.lower())
    if "live" in compact and "notlive" not in compact:
        return "live"
    return "fixture"


def resolve_results_path(cli_value: str | None, env_value: str | None) -> str | None:
    """Prefer the CLI option, then the environment variable; ignore blanks."""
    for candidate in (cli_value, env_value):
        if candidate and candidate.strip():
            return candidate.strip()
    return None


def _results_path(config: pytest.Config) -> str | None:
    state = _STATE
    mode: Literal["fixture", "live"] = state.mode if state is not None else "fixture"
    if mode == "live":
        cli_value = config.getoption("live_results", default=None)
        return resolve_results_path(cli_value, os.environ.get(LIVE_RESULTS_ENV))
    cli_value = config.getoption("reliability_results", default=None)
    return resolve_results_path(cli_value, os.environ.get(RELIABILITY_RESULTS_ENV))


def pytest_addoption(parser: pytest.Parser) -> None:
    """Register the optional results-output paths for both harnesses."""
    group = parser.getgroup("psx-mcp")
    group.addoption(
        RELIABILITY_RESULTS_OPTION,
        dest="reliability_results",
        metavar="PATH",
        default=None,
        help=(
            "Write a reliability results-JSON run record to PATH. "
            f"The {RELIABILITY_RESULTS_ENV} environment variable is accepted as a fallback."
        ),
    )
    group.addoption(
        LIVE_RESULTS_OPTION,
        dest="live_results",
        metavar="PATH",
        default=None,
        help=(
            "Write a live-suite results-JSON run record to PATH. "
            f"The {LIVE_RESULTS_ENV} environment variable is accepted as a fallback."
        ),
    )


def pytest_configure(config: pytest.Config) -> None:
    """Remember the session start time and whether live tests were selected."""
    global _STATE
    _STATE = _SessionState(
        started_at=datetime.now(UTC),
        mode=detect_mode(config.getoption("markexpr", default=None)),
    )


def pytest_unconfigure(config: pytest.Config) -> None:
    """Drop session state after the session finishes."""
    global _STATE
    _STATE = None


def pytest_collection_modifyitems(
    config: pytest.Config,
    items: list[pytest.Item],
) -> None:
    """Validate the active harness marker kwargs and remember matching node ids."""
    state = _STATE
    if state is None:
        return

    marker_name = marker_for_mode(state.mode)
    for item in items:
        marker = item.get_closest_marker(marker_name)
        if marker is None:
            continue
        missing = [
            key
            for key in REQUIRED_MARKER_KWARGS
            if not isinstance(marker.kwargs.get(key), str)
            or not str(marker.kwargs.get(key)).strip()
        ]
        if missing:
            raise pytest.UsageError(
                f"{marker_name} marker on {item.nodeid} requires non-empty keyword "
                f"arguments: {', '.join(missing)}"
            )
        state.case_nodeids.add(item.nodeid)


def pytest_runtest_logreport(report: TestReport) -> None:
    """Accumulate setup/call/teardown reports for the active harness cases."""
    state = _STATE
    if state is None or report.nodeid not in state.case_nodeids:
        return
    state.reports.setdefault(report.nodeid, []).append(report)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Write one run record when results output is requested and cases ran."""
    raw_path = _results_path(session.config)
    if not raw_path:
        return

    state = _STATE
    if state is None:
        return

    cases = _collect_cases(session, state)
    if not cases:
        return

    finished_at = datetime.now(UTC)
    harness: Literal["reliability", "live"] = "live" if state.mode == "live" else "reliability"
    run = RunRecord(
        schema_version=1,
        harness=harness,
        run_id=make_run_id(finished_at),
        started_at=state.started_at,
        finished_at=finished_at,
        duration_ms=int(round((finished_at - state.started_at).total_seconds() * 1000)),
        mode=state.mode,
        environment=capture_environment(),
        summary=summarize(cases),
        cases=cases,
    )

    path = Path(str(raw_path))
    try:
        record_run(path, run)
    except ResultsHistoryError as exc:
        raise pytest.UsageError(str(exc)) from exc

    _write_summary(session.config, path, run)


def _collect_cases(session: pytest.Session, state: _SessionState) -> list[CaseResult]:
    cases: list[CaseResult] = []
    marker_name = marker_for_mode(state.mode)
    for item in session.items:
        if item.nodeid not in state.case_nodeids:
            continue
        reports = state.reports.get(item.nodeid)
        if not reports:
            continue

        marker = item.get_closest_marker(marker_name)
        if marker is None:
            continue
        failed = next((report for report in reports if report.failed), None)
        if failed is not None:
            status: Literal["passed", "failed", "skipped"] = "failed"
            error = _error_from_report(failed)
        elif any(report.skipped for report in reports):
            status = "skipped"
            error = None
        else:
            status = "passed"
            error = None

        cases.append(
            CaseResult(
                id=str(marker.kwargs["case"]),
                tool=str(marker.kwargs["tool"]),
                description=str(marker.kwargs["description"]),
                status=status,
                duration_ms=int(round(sum(report.duration for report in reports) * 1000)),
                error=error,
            )
        )
    return cases


def _error_from_report(report: TestReport) -> CaseError:
    longrepr = report.longrepr
    message = str(longrepr) if longrepr is not None else "test failed without a report"
    crash = getattr(longrepr, "reprcrash", None)
    headline = getattr(crash, "message", None)
    if not isinstance(headline, str) or not headline:
        headline = message.splitlines()[0] if message else "failure"
    error_type = headline.split(":", 1)[0].strip() if ":" in headline else "Failure"
    return CaseError(
        type=error_type or "Failure",
        message=message[:4000],
        where=f"{report.nodeid}::{report.when}",
    )


def _write_summary(config: pytest.Config, path: Path, run: RunRecord) -> None:
    summary = run.summary
    rate = "n/a" if summary.pass_rate is None else f"{summary.pass_rate:.1%}"
    label = "Live" if run.harness == "live" else "Reliability"
    line = (
        f"{label} results written to {path}: "
        f"{summary.passed}/{summary.total} passed, {summary.failed} failed, "
        f"{summary.skipped} skipped (pass rate {rate})"
    )
    terminal = config.pluginmanager.get_plugin("terminalreporter")
    write_line: Any = getattr(terminal, "write_line", None)
    if callable(write_line):
        write_line(line)
    else:
        print(line)
