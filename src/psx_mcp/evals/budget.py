"""Hard request budget for the unattended Gemini eval.

The signed-off source policy caps the eval at ten model requests per run and one
run per day. The guard is deliberately simple: refuse to start when the prompt
count exceeds the cap, count every request, and raise if the cap is crossed.
"""

import os
import time
from collections.abc import Mapping
from dataclasses import dataclass, field

MAX_REQUESTS_ENV = "PSX_GEMINI_MAX_REQUESTS_PER_RUN"
DEFAULT_MAX_REQUESTS = 10
MIN_INTERVAL_ENV = "PSX_GEMINI_MIN_INTERVAL_SECONDS"
DEFAULT_MIN_INTERVAL_SECONDS = 12.0


class RequestBudgetError(RuntimeError):
    """The eval request budget is misconfigured or exhausted."""


class RequestBudgetConfigError(RequestBudgetError):
    """``PSX_GEMINI_MAX_REQUESTS_PER_RUN`` is not a positive integer."""


class RequestBudgetExceededError(RequestBudgetError):
    """A run would exceed the configured request cap."""


@dataclass
class RequestBudget:
    """A per-run request counter with a hard ceiling."""

    limit: int = DEFAULT_MAX_REQUESTS
    used: int = 0

    def __post_init__(self) -> None:
        if self.limit < 1:
            raise RequestBudgetConfigError(f"{MAX_REQUESTS_ENV} must be >= 1, got {self.limit}")
        if self.used < 0:
            raise ValueError(f"used must be >= 0, got {self.used}")

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "RequestBudget":
        """Read the cap from ``PSX_GEMINI_MAX_REQUESTS_PER_RUN``, defaulting to 10."""
        source = os.environ if environ is None else environ
        raw = source.get(MAX_REQUESTS_ENV)
        if raw is None or not raw.strip():
            return cls()
        try:
            limit = int(raw.strip())
        except ValueError as exc:
            raise RequestBudgetConfigError(
                f"{MAX_REQUESTS_ENV} must be an integer, got {raw!r}"
            ) from exc
        if limit < 1:
            raise RequestBudgetConfigError(f"{MAX_REQUESTS_ENV} must be >= 1, got {limit}")
        return cls(limit=limit)

    def start(self, prompt_count: int) -> None:
        """Refuse a run whose prompt count already exceeds the cap."""
        if prompt_count < 0:
            raise ValueError(f"prompt_count must be >= 0, got {prompt_count}")
        if prompt_count > self.limit:
            raise RequestBudgetExceededError(
                f"{prompt_count} prompts exceed the {MAX_REQUESTS_ENV} budget of "
                f"{self.limit} requests"
            )

    def consume(self) -> None:
        """Count one model request, raising before the cap is crossed."""
        if self.used >= self.limit:
            raise RequestBudgetExceededError(
                f"{MAX_REQUESTS_ENV} budget of {self.limit} requests is exhausted"
            )
        self.used += 1


@dataclass
class RequestPacer:
    """Keep sequential model calls under a low free-tier requests-per-minute cap."""

    min_interval_seconds: float = DEFAULT_MIN_INTERVAL_SECONDS
    _last_request_at: float | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        if self.min_interval_seconds < 0:
            raise RequestBudgetConfigError(
                f"{MIN_INTERVAL_ENV} must be >= 0, got {self.min_interval_seconds}"
            )

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "RequestPacer":
        """Read ``PSX_GEMINI_MIN_INTERVAL_SECONDS``, defaulting to 12 seconds."""
        source = os.environ if environ is None else environ
        raw = source.get(MIN_INTERVAL_ENV)
        if raw is None or not raw.strip():
            return cls()
        try:
            interval = float(raw.strip())
        except ValueError as exc:
            raise RequestBudgetConfigError(
                f"{MIN_INTERVAL_ENV} must be a number of seconds, got {raw!r}"
            ) from exc
        return cls(min_interval_seconds=interval)

    def wait(self) -> None:
        """Sleep only as long as needed to keep the configured spacing."""
        now = time.monotonic()
        if self._last_request_at is not None:
            remaining = self.min_interval_seconds - (now - self._last_request_at)
            if remaining > 0:
                time.sleep(remaining)
        self._last_request_at = time.monotonic()
