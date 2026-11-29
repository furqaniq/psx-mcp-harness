"""In-memory TTL cache with stale-serve fallback and per-key coalescing.

Each entry keeps the instant it was stored, so an expired value can still be
served during a brief source outage and its true age reported. Errors are not
cached; only a previously cached value may answer an outage.

Defaults (override with constructor args or environment variables):

- ``PSX_MCP_QUOTE_TTL_SECONDS`` — quote TTL, 120 seconds. Sector
  performance also uses this TTL because it is derived from quote-level
  KSE-100 rows.
- ``PSX_MCP_FUNDAMENTALS_TTL_SECONDS`` — financials TTL, 86 400 seconds.
"""

import asyncio
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any, TypeVar, cast

from psx_mcp.models import CacheInfo, CacheStatus

T = TypeVar("T")

DEFAULT_QUOTE_TTL_SECONDS = 120.0
DEFAULT_FUNDAMENTALS_TTL_SECONDS = 86_400.0
QUOTE_TTL_ENV = "PSX_MCP_QUOTE_TTL_SECONDS"
FUNDAMENTALS_TTL_ENV = "PSX_MCP_FUNDAMENTALS_TTL_SECONDS"


@dataclass(frozen=True)
class CacheConfig:
    """TTL policy for cached source data."""

    quote_ttl_seconds: float = DEFAULT_QUOTE_TTL_SECONDS
    fundamentals_ttl_seconds: float = DEFAULT_FUNDAMENTALS_TTL_SECONDS

    def __post_init__(self) -> None:
        if self.quote_ttl_seconds < 0:
            raise ValueError("quote_ttl_seconds must not be negative")
        if self.fundamentals_ttl_seconds < 0:
            raise ValueError("fundamentals_ttl_seconds must not be negative")

    @classmethod
    def from_env(cls) -> "CacheConfig":
        """Build a config from the environment, falling back to defaults."""
        return cls(
            quote_ttl_seconds=_env_seconds(QUOTE_TTL_ENV, DEFAULT_QUOTE_TTL_SECONDS),
            fundamentals_ttl_seconds=_env_seconds(
                FUNDAMENTALS_TTL_ENV, DEFAULT_FUNDAMENTALS_TTL_SECONDS
            ),
        )

    @property
    def quote_ttl(self) -> timedelta:
        return timedelta(seconds=self.quote_ttl_seconds)

    @property
    def fundamentals_ttl(self) -> timedelta:
        return timedelta(seconds=self.fundamentals_ttl_seconds)


@dataclass(frozen=True)
class CacheResult[T]:
    """A value returned from the cache or freshly loaded into it."""

    value: T
    status: CacheStatus
    age_seconds: int
    ttl_seconds: int

    def info(self) -> CacheInfo:
        return CacheInfo(
            status=self.status,
            age_seconds=self.age_seconds,
            ttl_seconds=self.ttl_seconds,
        )


@dataclass(frozen=True)
class _Entry[T]:
    value: T
    stored_at: datetime


class AsyncTTLCache:
    """A TTL store that coalesces identical in-flight loads per key."""

    def __init__(
        self,
        clock: Callable[[], datetime] | None = None,
        config: CacheConfig | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self.config = config or CacheConfig.from_env()
        self._entries: dict[str, _Entry[Any]] = {}
        self._inflight: dict[str, asyncio.Task[CacheResult[Any]]] = {}

    async def fetch(
        self,
        key: str,
        ttl: timedelta,
        loader: Callable[[], Awaitable[T]],
        *,
        serve_stale_on: Callable[[Exception], bool] | None = None,
    ) -> CacheResult[T]:
        """Return a fresh cached value or load one, coalescing identical keys.

        If ``loader`` fails and ``serve_stale_on`` accepts the exception, the
        last cached value is returned with :attr:`CacheStatus.STALE` instead.
        """
        cached = self._entries.get(key)
        if cached is not None and self._is_fresh(cached, ttl):
            return self._result(cached, CacheStatus.HIT, ttl)

        task = self._inflight.get(key)
        if task is None or task.done():
            task = asyncio.create_task(self._load(key, ttl, loader, serve_stale_on))
            self._inflight[key] = task
            task.add_done_callback(partial(self._discard, key))
        return cast("CacheResult[T]", await asyncio.shield(task))

    async def _load(
        self,
        key: str,
        ttl: timedelta,
        loader: Callable[[], Awaitable[T]],
        serve_stale_on: Callable[[Exception], bool] | None,
    ) -> CacheResult[T]:
        try:
            value = await loader()
            self._entries[key] = _Entry(value=value, stored_at=self._clock())
            return CacheResult(
                value=value,
                status=CacheStatus.MISS,
                age_seconds=0,
                ttl_seconds=int(ttl.total_seconds()),
            )
        except Exception as exc:
            cached = self._entries.get(key)
            if cached is not None and serve_stale_on is not None and serve_stale_on(exc):
                return self._result(cached, CacheStatus.STALE, ttl)
            raise

    def _is_fresh(self, entry: _Entry[Any], ttl: timedelta) -> bool:
        return self._clock() - entry.stored_at < ttl

    def _result(self, entry: _Entry[Any], status: CacheStatus, ttl: timedelta) -> CacheResult[Any]:
        return CacheResult(
            value=entry.value,
            status=status,
            age_seconds=_age_seconds(self._clock() - entry.stored_at),
            ttl_seconds=int(ttl.total_seconds()),
        )

    def _discard(self, key: str, task: "asyncio.Task[CacheResult[Any]]") -> None:
        if self._inflight.get(key) is task:
            del self._inflight[key]
        if not task.cancelled():
            task.exception()


def _age_seconds(elapsed: timedelta) -> int:
    return max(0, int(elapsed.total_seconds()))


def _env_seconds(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number of seconds, got {raw!r}") from exc
    if value < 0:
        raise ValueError(f"{name} must not be negative, got {value}")
    return value
