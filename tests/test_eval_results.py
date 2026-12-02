"""Unit tests for the eval results schema, history writer, and atomicity."""

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from psx_mcp.evals.results import (
    EVAL_HARNESS,
    MAX_RUNS,
    EvalHistoryError,
    EvalPromptResult,
    EvalRunRecord,
    append_eval_run,
    empty_eval_history,
    load_eval_history,
    record_eval_run,
    resolve_eval_results_path,
    summarize_prompt_results,
    write_eval_history,
)
from psx_mcp.harness.results import capture_environment

STARTED_AT = datetime(2026, 12, 2, 17, 0, tzinfo=UTC)


def prompt_result(
    prompt_id: str = "quote.ogdc",
    status: str = "passed",
    *,
    failure_kinds: list[str] | None = None,
    duration_ms: int = 5,
) -> EvalPromptResult:
    return EvalPromptResult(
        id=prompt_id,
        tool="get_quote",
        prompt="What is OGDC trading at?",
        expected_tool="get_quote",
        actual_tool="get_quote" if status == "passed" else None,
        expected_args={"symbol": "OGDC"},
        actual_args={"symbol": "OGDC"} if status == "passed" else None,
        status=status,  # type: ignore[arg-type]
        failure_kinds=failure_kinds or [],
        messages=[] if status == "passed" else ["the call did not match"],
        duration_ms=duration_ms,
    )


def run_record(
    *,
    run_id: str = "run-20261202T170000Z-abc123",
    finished_at: datetime | None = None,
    prompts: list[EvalPromptResult] | None = None,
) -> EvalRunRecord:
    finished = finished_at or STARTED_AT + timedelta(seconds=2)
    prompt_list = prompts if prompts is not None else [prompt_result()]
    return EvalRunRecord(
        schema_version=1,
        harness=EVAL_HARNESS,
        run_id=run_id,
        started_at=STARTED_AT,
        finished_at=finished,
        duration_ms=2_000,
        model="fake-model",
        request_budget=10,
        environment=capture_environment(),
        summary=summarize_prompt_results(prompt_list),
        prompts=prompt_list,
    )


def test_harness_constant_is_eval() -> None:
    assert EVAL_HARNESS == "eval"


def test_summary_counts_passed_failed_and_each_failure_kind() -> None:
    summary = summarize_prompt_results(
        [
            prompt_result("quote.ogdc"),
            prompt_result("quote.hbl", "failed", failure_kinds=["wrong_tool"]),
            prompt_result(
                "search.company_name",
                "failed",
                failure_kinds=["missing_arg", "wrong_tool"],
            ),
        ]
    )

    assert summary.total == 3
    assert summary.passed == 1
    assert summary.failed == 2
    assert summary.pass_rate == pytest.approx(1 / 3)
    assert summary.failure_kinds["wrong_tool"] == 2
    assert summary.failure_kinds["missing_arg"] == 1
    assert summary.failure_kinds["mismatched_value"] == 0
    assert summary.failure_kinds["unexpected_arg"] == 0
    assert summary.failure_kinds["model_error"] == 0


def test_run_record_serializes_stable_keys_and_zulu_timestamps() -> None:
    payload = run_record().model_dump(mode="json")

    assert list(payload) == [
        "schema_version",
        "harness",
        "run_id",
        "started_at",
        "finished_at",
        "duration_ms",
        "model",
        "request_budget",
        "environment",
        "summary",
        "prompts",
    ]
    assert payload["harness"] == "eval"
    assert payload["started_at"] == "2026-12-02T17:00:00Z"
    assert payload["finished_at"] == "2026-12-02T17:00:02Z"
    assert payload["prompts"][0]["id"] == "quote.ogdc"


def test_history_round_trips_and_keeps_newest_last(tmp_path: Path) -> None:
    path = tmp_path / "results" / "eval" / "history.json"

    record_eval_run(path, run_record())
    record_eval_run(path, run_record(run_id="run-20261202T170100Z-def456"))

    text = path.read_text(encoding="utf-8")
    assert text.endswith("\n")
    assert not list(path.parent.glob("*.tmp"))

    history = load_eval_history(path)
    assert history.harness == EVAL_HARNESS
    assert [run.run_id for run in history.runs] == [
        "run-20261202T170000Z-abc123",
        "run-20261202T170100Z-def456",
    ]
    assert history.updated_at == history.runs[-1].finished_at
    assert history.runs[-1].summary.total == 1


def test_history_caps_at_fifty_runs(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    history = empty_eval_history(STARTED_AT)
    for index in range(MAX_RUNS + 3):
        history = append_eval_run(
            history,
            run_record(
                run_id=f"run-20261202T1700{index:02d}Z-abc123",
                finished_at=STARTED_AT + timedelta(seconds=index),
            ),
        )

    write_eval_history(path, history)

    loaded = load_eval_history(path)
    assert len(loaded.runs) == MAX_RUNS
    assert loaded.runs[-1].run_id == f"run-20261202T1700{MAX_RUNS + 2:02d}Z-abc123"


def test_write_is_atomic_and_preserves_the_previous_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "history.json"
    record_eval_run(path, run_record())
    before = path.read_text(encoding="utf-8")

    def fail_replace(source: str, destination: Path) -> None:
        raise OSError("simulated replace failure")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError, match="simulated"):
        write_eval_history(path, append_eval_run(empty_eval_history(STARTED_AT), run_record()))

    assert path.read_text(encoding="utf-8") == before
    assert not list(tmp_path.glob("*.tmp"))


def test_malformed_history_fails_loudly(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    path.write_text("{not json", encoding="utf-8")

    with pytest.raises(EvalHistoryError, match="history.json"):
        load_eval_history(path)


def test_wrong_shape_history_fails_loudly(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    path.write_text(json.dumps({"schema_version": 1, "harness": "eval"}), encoding="utf-8")

    with pytest.raises(EvalHistoryError, match="schema"):
        load_eval_history(path)


def test_inconsistent_summary_is_rejected_on_load(tmp_path: Path) -> None:
    payload = {
        "schema_version": 1,
        "harness": EVAL_HARNESS,
        "updated_at": "2026-12-02T17:00:02Z",
        "runs": [run_record().model_dump(mode="json")],
    }
    payload["runs"][0]["summary"]["pass_rate"] = 0.25
    path = tmp_path / "history.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(EvalHistoryError, match="pass_rate"):
        load_eval_history(path)


def test_history_rejects_a_non_eval_harness(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    payload = {
        "schema_version": 1,
        "harness": "reliability",
        "updated_at": "2026-12-02T17:00:02Z",
        "runs": [],
    }
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(EvalHistoryError, match="expected 'eval'"):
        load_eval_history(path)


def test_results_path_prefers_the_cli_then_the_environment() -> None:
    assert resolve_eval_results_path("cli.json", "env.json") == Path("cli.json")
    assert resolve_eval_results_path(None, "env.json") == Path("env.json")
    assert resolve_eval_results_path(None, None) == Path("results/eval/history.json")
