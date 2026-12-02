"""Unit tests for the results JSON models, history writer, and metadata."""

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from psx_mcp.harness.results import (
    HARNESS,
    MAX_RUNS,
    SCHEMA_VERSION,
    CaseError,
    CaseResult,
    ResultsHistoryError,
    RunRecord,
    append_run,
    capture_environment,
    compute_pass_rate,
    empty_history,
    load_history,
    make_run_id,
    record_run,
    summarize,
    write_history,
)

STARTED_AT = datetime(2026, 11, 30, 17, 0, tzinfo=UTC)


def case(
    case_id: str = "quote.schema",
    status: str = "passed",
    *,
    duration_ms: int = 4,
    error: CaseError | None = None,
) -> CaseResult:
    return CaseResult(
        id=case_id,
        tool="get_quote",
        description="Quote payload matches the domain schema",
        status=status,  # type: ignore[arg-type]
        duration_ms=duration_ms,
        error=error,
    )


def run(
    *,
    run_id: str = "run-20261130T170000Z-abc123",
    finished_at: datetime | None = None,
    cases: list[CaseResult] | None = None,
    harness: str = HARNESS,
    mode: str = "fixture",
) -> RunRecord:
    finished = finished_at or STARTED_AT + timedelta(seconds=2)
    case_list = cases if cases is not None else [case()]
    return RunRecord(
        schema_version=SCHEMA_VERSION,
        harness=harness,  # type: ignore[arg-type]
        run_id=run_id,
        started_at=STARTED_AT,
        finished_at=finished,
        duration_ms=2_000,
        mode=mode,  # type: ignore[arg-type]
        environment=capture_environment(),
        summary=summarize(case_list),
        cases=case_list,
    )


def test_make_run_id_is_timestamped_and_unique() -> None:
    ids = {make_run_id(STARTED_AT) for _ in range(100)}

    assert len(ids) == 100
    assert all(re.fullmatch(r"run-\d{8}T\d{6}Z-[0-9a-f]{6}", run_id) for run_id in ids)


def test_pass_rate_excludes_skipped_and_handles_zero_denominator() -> None:
    assert compute_pass_rate(3, 1) == pytest.approx(0.75)
    assert compute_pass_rate(0, 0) is None
    assert compute_pass_rate(0, 2) == 0.0

    summary = summarize([case(), case("search.exact_ticker"), case("x", "skipped")])
    assert summary.total == 3
    assert summary.passed == 2
    assert summary.failed == 0
    assert summary.skipped == 1
    assert summary.pass_rate == 1.0

    all_skipped = summarize([case("x", "skipped")])
    assert all_skipped.total == 1
    assert all_skipped.pass_rate is None


def test_summary_counts_failures_and_excludes_them_from_the_rate() -> None:
    failed = case(
        "quote.sanity",
        "failed",
        error=CaseError(type="AssertionError", message="bad", where="x"),
    )
    summary = summarize([case(), failed, case("x", "skipped")])

    assert summary.passed == 1
    assert summary.failed == 1
    assert summary.skipped == 1
    assert summary.pass_rate == 0.5


def test_run_record_serializes_stable_keys_and_zulu_timestamps() -> None:
    payload = run().model_dump(mode="json")

    assert list(payload) == [
        "schema_version",
        "harness",
        "run_id",
        "started_at",
        "finished_at",
        "duration_ms",
        "mode",
        "environment",
        "summary",
        "cases",
    ]
    assert payload["started_at"] == "2026-11-30T17:00:00Z"
    assert payload["finished_at"] == "2026-11-30T17:00:02Z"
    assert payload["environment"]["ci"] is False or isinstance(payload["environment"]["ci"], bool)


def test_empty_history_and_missing_file(tmp_path: Path) -> None:
    history = empty_history(STARTED_AT)
    assert history.schema_version == SCHEMA_VERSION
    assert history.harness == HARNESS
    assert history.runs == []

    path = tmp_path / "results" / "history.json"
    assert load_history(path).runs == []


def test_append_run_caps_history_and_keeps_newest_last() -> None:
    history = empty_history(STARTED_AT)
    for index in range(MAX_RUNS + 3):
        history = append_run(
            history,
            run(run_id=f"run-20261130T1700{index:02d}Z-abc123", finished_at=STARTED_AT),
        )

    assert len(history.runs) == MAX_RUNS
    assert history.runs[-1].run_id == f"run-20261130T1700{MAX_RUNS + 2:02d}Z-abc123"
    assert history.updated_at == history.runs[-1].finished_at


def test_record_run_round_trips_and_writes_a_trailing_newline(tmp_path: Path) -> None:
    path = tmp_path / "results" / "history.json"

    record_run(path, run())
    record_run(path, run(run_id="run-20261130T170100Z-def456"))

    text = path.read_text(encoding="utf-8")
    assert text.endswith("\n")
    assert not list(path.parent.glob("*.tmp"))

    history = load_history(path)
    assert [entry.run_id for entry in history.runs] == [
        "run-20261130T170000Z-abc123",
        "run-20261130T170100Z-def456",
    ]
    assert history.runs[-1].summary.total == 1


def test_write_history_uses_injected_models(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    history = append_run(empty_history(STARTED_AT), run())

    write_history(path, history)

    assert json.loads(path.read_text(encoding="utf-8"))["harness"] == HARNESS


def test_malformed_json_history_raises_a_clear_error(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    path.write_text("{not json", encoding="utf-8")

    with pytest.raises(ResultsHistoryError, match="history.json"):
        load_history(path)


def test_wrong_shape_history_raises_a_clear_error(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    path.write_text(json.dumps({"schema_version": 1, "harness": "reliability"}), encoding="utf-8")

    with pytest.raises(ResultsHistoryError, match="schema"):
        load_history(path)


def test_inconsistent_summary_is_rejected_on_load(tmp_path: Path) -> None:
    payload = {
        "schema_version": SCHEMA_VERSION,
        "harness": HARNESS,
        "updated_at": "2026-11-30T17:00:02Z",
        "runs": [run().model_dump(mode="json")],
    }
    payload["runs"][0]["summary"]["pass_rate"] = 0.25
    path = tmp_path / "history.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ResultsHistoryError, match="pass_rate"):
        load_history(path)


def test_environment_capture_never_crashes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CI", raising=False)

    environment = capture_environment()

    assert environment.python.startswith("3.")
    assert environment.platform
    assert isinstance(environment.ci, bool)
    assert environment.git_sha is None or isinstance(environment.git_sha, str)
    assert environment.git_dirty is None or isinstance(environment.git_dirty, bool)


def test_failed_case_error_round_trips(tmp_path: Path) -> None:
    error = CaseError(type="AssertionError", message="x" * 5_000, where="tests/test_x.py::test_x")
    path = tmp_path / "history.json"

    record_run(path, run(cases=[case("quote.sanity", "failed", error=error)]))

    loaded = load_history(path).runs[0].cases[0]
    assert loaded.status == "failed"
    assert loaded.error is not None
    assert len(loaded.error.message) == 5_000


def test_live_history_round_trips_with_its_own_harness(tmp_path: Path) -> None:
    path = tmp_path / "live" / "history.json"

    record_run(path, run(harness="live", mode="live"))

    history = load_history(path, harness="live")
    assert history.harness == "live"
    assert history.runs[-1].harness == "live"
    assert history.runs[-1].mode == "live"


def test_history_rejects_a_different_harness(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    record_run(path, run(harness="live", mode="live"))

    with pytest.raises(ResultsHistoryError, match="expected 'reliability'"):
        load_history(path)


def test_append_run_rejects_a_mismatched_harness() -> None:
    history = empty_history(STARTED_AT, harness="live")

    with pytest.raises(ValueError, match="harness"):
        append_run(history, run(harness="reliability"))
