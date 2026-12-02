"""Stable results-JSON models and an atomic history writer.

One file, ``results/reliability/history.json``, is consumed by the dashboard
and by Playwright. It holds the last :data:`MAX_RUNS` runs, newest last. The
schema is deliberately versioned and appends are atomic so a failed CI run
cannot truncate prior history.
"""

import contextlib
import json
import math
import os
import platform
import secrets
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    Field,
    PlainSerializer,
    ValidationError,
    model_validator,
)

from psx_mcp import DISTRIBUTION_NAME
from psx_mcp.harness.fixtures import repo_root

SCHEMA_VERSION: Literal[1] = 1
Harness = Literal["reliability", "live"]
HARNESS: Literal["reliability"] = "reliability"
MAX_RUNS = 50
MAX_ERROR_MESSAGE = 4_000


def _format_utc(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


UtcDateTime = Annotated[AwareDatetime, PlainSerializer(_format_utc, return_type=str)]


class ResultsHistoryError(ValueError):
    """The committed history file is unreadable or invalid."""


class CaseError(BaseModel):
    """The first failure recorded for one reliability case."""

    type: str = Field(min_length=1)
    message: str
    where: str = Field(min_length=1)


class CaseResult(BaseModel):
    """One reliability case and its outcome."""

    id: str = Field(min_length=1)
    tool: str = Field(min_length=1)
    description: str = Field(min_length=1)
    status: Literal["passed", "failed", "skipped"]
    duration_ms: int = Field(ge=0)
    error: CaseError | None = None


class RunEnvironment(BaseModel):
    """The environment that produced one run."""

    python: str
    platform: str
    package_version: str | None
    git_sha: str | None
    git_dirty: bool | None
    ci: bool


class RunSummary(BaseModel):
    """Aggregate counts for one run; skipped cases are excluded from the rate."""

    total: int = Field(ge=0)
    passed: int = Field(ge=0)
    failed: int = Field(ge=0)
    skipped: int = Field(ge=0)
    pass_rate: float | None

    @model_validator(mode="after")
    def _check_consistency(self) -> "RunSummary":
        if self.total != self.passed + self.failed + self.skipped:
            raise ValueError("summary total must equal passed + failed + skipped")
        expected = compute_pass_rate(self.passed, self.failed)
        if expected is None:
            if self.pass_rate is not None:
                raise ValueError("summary pass_rate must be null when no case passed or failed")
        elif self.pass_rate is None or not math.isclose(
            self.pass_rate, expected, rel_tol=1e-9, abs_tol=1e-9
        ):
            raise ValueError(
                f"summary pass_rate must equal {expected} for "
                f"{self.passed} passed and {self.failed} failed"
            )
        return self


class RunRecord(BaseModel):
    """One reliability or live run."""

    schema_version: Literal[1]
    harness: Harness
    run_id: str = Field(min_length=1)
    started_at: UtcDateTime
    finished_at: UtcDateTime
    duration_ms: int = Field(ge=0)
    mode: Literal["fixture", "live"]
    environment: RunEnvironment
    summary: RunSummary
    cases: list[CaseResult]


class History(BaseModel):
    """The committed history file: newest run last, capped at 50 runs."""

    schema_version: Literal[1]
    harness: Harness
    updated_at: UtcDateTime
    runs: list[RunRecord]

    @model_validator(mode="after")
    def _check_cap(self) -> "History":
        if len(self.runs) > MAX_RUNS:
            raise ValueError(f"history may contain at most {MAX_RUNS} runs")
        return self


def compute_pass_rate(passed: int, failed: int) -> float | None:
    """Return ``passed / (passed + failed)``, or ``None`` with no decided cases."""
    denominator = passed + failed
    if denominator <= 0:
        return None
    return passed / denominator


def summarize(cases: Sequence[CaseResult]) -> RunSummary:
    """Build the aggregate counts and pass rate for ``cases``."""
    passed = sum(1 for case in cases if case.status == "passed")
    failed = sum(1 for case in cases if case.status == "failed")
    skipped = sum(1 for case in cases if case.status == "skipped")
    return RunSummary(
        total=len(cases),
        passed=passed,
        failed=failed,
        skipped=skipped,
        pass_rate=compute_pass_rate(passed, failed),
    )


def make_run_id(now: datetime | None = None) -> str:
    """Return a UTC-timestamped run id with a short random suffix."""
    moment = (now or datetime.now(UTC)).astimezone(UTC)
    return f"run-{moment:%Y%m%dT%H%M%SZ}-{secrets.token_hex(3)}"


def capture_environment() -> RunEnvironment:
    """Capture runtime and git context, tolerating missing git metadata."""
    git_sha_result = _run_git(["rev-parse", "--short", "HEAD"])
    git_status_result = _run_git(["status", "--porcelain"])

    git_sha: str | None = None
    if git_sha_result is not None and git_sha_result.returncode == 0:
        git_sha = git_sha_result.stdout.strip() or None

    git_dirty: bool | None = None
    if git_status_result is not None and git_status_result.returncode == 0:
        git_dirty = bool(git_status_result.stdout.strip())

    return RunEnvironment(
        python=platform.python_version(),
        platform=f"{sys.platform}-{platform.machine() or 'unknown'}",
        package_version=_package_version(),
        git_sha=git_sha,
        git_dirty=git_dirty,
        ci=bool(os.environ.get("CI")),
    )


def empty_history(now: datetime | None = None, *, harness: Harness = HARNESS) -> History:
    """Return an empty, valid history anchored at ``now``."""
    return History(
        schema_version=SCHEMA_VERSION,
        harness=harness,
        updated_at=now or datetime.now(UTC),
        runs=[],
    )


def load_history(path: Path, *, harness: Harness = HARNESS) -> History:
    """Load and validate history for ``harness``, or return an empty history when absent."""
    file_path = Path(path)
    if not file_path.is_file():
        return empty_history(harness=harness)

    try:
        raw = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ResultsHistoryError(f"Invalid results history file at {file_path}: {exc}") from exc

    try:
        history = History.model_validate(raw)
    except ValidationError as exc:
        raise ResultsHistoryError(
            f"Invalid results history file or schema at {file_path}: {exc}"
        ) from exc

    if history.harness != harness:
        raise ResultsHistoryError(
            f"Results history at {file_path} is for harness {history.harness!r}, "
            f"expected {harness!r}"
        )
    return history


def append_run(
    history: History,
    run: RunRecord,
    *,
    max_runs: int = MAX_RUNS,
) -> History:
    """Append ``run``, keep the newest ``max_runs`` entries, refresh ``updated_at``."""
    if max_runs < 1:
        raise ValueError(f"max_runs must be >= 1, got {max_runs}")
    if run.harness != history.harness:
        raise ValueError(
            f"run harness {run.harness!r} does not match history harness {history.harness!r}"
        )
    runs = [*history.runs, run][-max_runs:]
    return History(
        schema_version=SCHEMA_VERSION,
        harness=history.harness,
        updated_at=run.finished_at,
        runs=runs,
    )


def write_history(path: Path, history: History) -> None:
    """Write history atomically with stable key order and a trailing newline."""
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


def record_run(
    path: Path,
    run: RunRecord,
    *,
    max_runs: int = MAX_RUNS,
) -> History:
    """Load, append, cap, and atomically persist one run."""
    history = append_run(load_history(path, harness=run.harness), run, max_runs=max_runs)
    write_history(path, history)
    return history


def _package_version() -> str | None:
    try:
        return version(DISTRIBUTION_NAME)
    except PackageNotFoundError:
        return None


def _run_git(args: Sequence[str]) -> subprocess.CompletedProcess[str] | None:
    root = repo_root()
    if root is None:
        return None
    try:
        return subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
