"""Versioned eval results, per-prompt detail, and an atomic history writer.

``results/eval/history.json`` holds the last :data:`MAX_RUNS` runs, newest last,
with ``"harness": "eval"``. The shape mirrors the reliability/live histories but
keeps model-specific detail: expected versus actual tool and arguments, failure
kinds, and per-kind failure counts.
"""

import contextlib
import json
import math
import os
import tempfile
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, model_validator

from psx_mcp.evals.scoring import FailureKind
from psx_mcp.harness.results import (
    MAX_RUNS,
    RunEnvironment,
    UtcDateTime,
    compute_pass_rate,
)

EVAL_HARNESS: Literal["eval"] = "eval"
EVAL_SCHEMA_VERSION: Literal[1] = 1
RESULTS_ENV = "PSX_EVAL_RESULTS"
DEFAULT_RESULTS_PATH = Path("results/eval/history.json")


class EvalHistoryError(ValueError):
    """The committed eval history file is unreadable or invalid."""


class EvalPromptResult(BaseModel):
    """One prompt, the expected call, the model's call, and the score."""

    id: str = Field(min_length=1)
    tool: str = Field(min_length=1)
    prompt: str = Field(min_length=1)
    expected_tool: str = Field(min_length=1)
    actual_tool: str | None = None
    expected_args: dict[str, Any]
    actual_args: dict[str, Any] | None = None
    status: Literal["passed", "failed"]
    failure_kinds: list[FailureKind] = Field(default_factory=list)
    messages: list[str] = Field(default_factory=list)
    duration_ms: int = Field(ge=0)


class EvalSummary(BaseModel):
    """Aggregate counts and per-failure-kind counts for one eval run."""

    total: int = Field(ge=0)
    passed: int = Field(ge=0)
    failed: int = Field(ge=0)
    pass_rate: float | None
    failure_kinds: dict[str, int]

    @model_validator(mode="after")
    def _check_consistency(self) -> "EvalSummary":
        if self.total != self.passed + self.failed:
            raise ValueError("summary total must equal passed + failed")
        expected = compute_pass_rate(self.passed, self.failed)
        if expected is None:
            if self.pass_rate is not None:
                raise ValueError("summary pass_rate must be null when no prompt passed or failed")
        elif self.pass_rate is None or not math.isclose(
            self.pass_rate, expected, rel_tol=1e-9, abs_tol=1e-9
        ):
            raise ValueError(
                f"summary pass_rate must equal {expected} for "
                f"{self.passed} passed and {self.failed} failed"
            )

        expected_kinds = {kind.value for kind in FailureKind}
        if set(self.failure_kinds) != expected_kinds:
            raise ValueError(
                f"summary failure_kinds must contain exactly: {', '.join(sorted(expected_kinds))}"
            )
        if any(count < 0 for count in self.failure_kinds.values()):
            raise ValueError("summary failure_kinds counts must be non-negative")
        return self


class EvalRunRecord(BaseModel):
    """One model-backed tool-use eval run."""

    schema_version: Literal[1]
    harness: Literal["eval"]
    run_id: str = Field(min_length=1)
    started_at: UtcDateTime
    finished_at: UtcDateTime
    duration_ms: int = Field(ge=0)
    model: str = Field(min_length=1)
    request_budget: int = Field(ge=1)
    environment: RunEnvironment
    summary: EvalSummary
    prompts: list[EvalPromptResult]


class EvalHistory(BaseModel):
    """The committed eval history: newest run last, capped at 50 runs."""

    schema_version: Literal[1]
    harness: Literal["eval"]
    updated_at: UtcDateTime
    runs: list[EvalRunRecord]

    @model_validator(mode="after")
    def _check_cap(self) -> "EvalHistory":
        if len(self.runs) > MAX_RUNS:
            raise ValueError(f"history may contain at most {MAX_RUNS} runs")
        return self


def summarize_prompt_results(prompts: Sequence[EvalPromptResult]) -> EvalSummary:
    """Count passes, failures, and distinct failure kinds across one run."""
    passed = sum(1 for prompt in prompts if prompt.status == "passed")
    failed = sum(1 for prompt in prompts if prompt.status == "failed")
    counts = {kind.value: 0 for kind in FailureKind}
    for prompt in prompts:
        for kind in set(prompt.failure_kinds):
            counts[kind.value] += 1
    return EvalSummary(
        total=len(prompts),
        passed=passed,
        failed=failed,
        pass_rate=compute_pass_rate(passed, failed),
        failure_kinds=counts,
    )


def empty_eval_history(now: datetime | None = None) -> EvalHistory:
    """Return an empty, valid eval history anchored at ``now``."""
    return EvalHistory(
        schema_version=EVAL_SCHEMA_VERSION,
        harness=EVAL_HARNESS,
        updated_at=now or datetime.now(UTC),
        runs=[],
    )


def load_eval_history(path: Path) -> EvalHistory:
    """Load and validate eval history, or return an empty history when absent."""
    file_path = Path(path)
    if not file_path.is_file():
        return empty_eval_history()

    try:
        raw = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EvalHistoryError(f"Invalid eval results history file at {file_path}: {exc}") from exc

    if isinstance(raw, dict) and raw.get("harness") not in (None, EVAL_HARNESS):
        raise EvalHistoryError(
            f"Eval results history at {file_path} is for harness {raw.get('harness')!r}, "
            f"expected {EVAL_HARNESS!r}"
        )

    try:
        history = EvalHistory.model_validate(raw)
    except ValidationError as exc:
        raise EvalHistoryError(
            f"Invalid eval results history file or schema at {file_path}: {exc}"
        ) from exc

    return history


def append_eval_run(
    history: EvalHistory,
    run: EvalRunRecord,
    *,
    max_runs: int = MAX_RUNS,
) -> EvalHistory:
    """Append ``run``, keep the newest ``max_runs`` entries, refresh ``updated_at``."""
    if max_runs < 1:
        raise ValueError(f"max_runs must be >= 1, got {max_runs}")
    if run.harness != history.harness:
        raise ValueError(
            f"run harness {run.harness!r} does not match history harness {history.harness!r}"
        )
    runs = [*history.runs, run][-max_runs:]
    return EvalHistory(
        schema_version=EVAL_SCHEMA_VERSION,
        harness=history.harness,
        updated_at=run.finished_at,
        runs=runs,
    )


def write_eval_history(path: Path, history: EvalHistory) -> None:
    """Write eval history atomically with stable key order and a trailing newline."""
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(history.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n"

    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{file_path.name}.", suffix=".tmp", dir=file_path.parent, text=True
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, file_path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temporary)
        raise


def record_eval_run(
    path: Path,
    run: EvalRunRecord,
    *,
    max_runs: int = MAX_RUNS,
) -> EvalHistory:
    """Load, append, cap, and atomically persist one eval run."""
    history = append_eval_run(load_eval_history(path), run, max_runs=max_runs)
    write_eval_history(path, history)
    return history


def resolve_eval_results_path(cli_value: str | None, env_value: str | None) -> Path:
    """Prefer ``--results``, then ``PSX_EVAL_RESULTS``, then the committed default."""
    for candidate in (cli_value, env_value):
        if candidate and candidate.strip():
            return Path(candidate.strip())
    return DEFAULT_RESULTS_PATH


__all__ = [
    "DEFAULT_RESULTS_PATH",
    "EVAL_HARNESS",
    "EVAL_SCHEMA_VERSION",
    "MAX_RUNS",
    "RESULTS_ENV",
    "EvalHistory",
    "EvalHistoryError",
    "EvalPromptResult",
    "EvalRunRecord",
    "EvalSummary",
    "append_eval_run",
    "empty_eval_history",
    "load_eval_history",
    "record_eval_run",
    "resolve_eval_results_path",
    "summarize_prompt_results",
    "write_eval_history",
]
