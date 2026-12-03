"""Repeated and concurrent request hardening for the cache and polite HTTP path.

These tests exercise the real tool orchestration (`tools.quotes`), the shared
TTL cache, and the real `PoliteHttpClient` retry loop through the tool layer.
They assert externally visible outcomes (response envelopes, cache status, and
upstream request counts) rather than private helper state.

The autouse socket guard in `tests/conftest.py` stays in force: the HTTP case
replays the committed company page through `respx`.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import respx

from psx_mcp.cache import AsyncTTLCache, CacheConfig
from psx_mcp.errors import ErrorKind, QuoteSourceError
from psx_mcp.models import Quote, SourceRef
from psx_mcp.sources.http import HttpPolicy, PoliteHttpClient
from psx_mcp.sources.psx_portal import PSXPortalSource
from psx_mcp.tools import quotes

pytestmark = pytest.mark.usefixtures("allow_robots")

ROBOTS_URL = "https://dps.psx.com.pk/robots.txt"
COMPANY_URL = "https://dps.psx.com.pk/company/OGDC"
HTML_FIXTURE = Path(__file__).parent.parent / "fixtures" / "psx_portal" / "company_OGDC.html"
CONCURRENT_CALLS = 40
T0 = datetime(2026, 11, 27, 11, 54, tzinfo=UTC)


class FakeClock:
    def __init__(self, now: datetime = T0) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def make_quote(symbol: str, at: datetime, price: float = 100.0) -> Quote:
    return Quote(
        symbol=symbol,
        name=f"{symbol} Limited",
        sector="TEST",
        price=price,
        change=1.0,
        change_percent=1.01,
        open=99.0,
        high=101.0,
        low=98.0,
        volume=1000,
        previous_close=99.0,
        data_timestamp=at,
    )


@dataclass
class FakeSource:
    now: Callable[[], datetime]
    failure: QuoteSourceError | None = None
    price: float = 100.0
    calls: list[str] = field(default_factory=list)

    def source_ref(self, symbol: str) -> SourceRef:
        return SourceRef(name="Fake Source", url=f"https://example.test/{symbol}")

    async def get_quote(self, symbol: str) -> Quote:
        self.calls.append(symbol)
        if self.failure is not None:
            raise self.failure
        return make_quote(symbol, self.now(), price=self.price)


def new_cache(clock: FakeClock, ttl_seconds: float = 120.0) -> AsyncTTLCache:
    return AsyncTTLCache(
        clock=clock,
        config=CacheConfig(quote_ttl_seconds=ttl_seconds, fundamentals_ttl_seconds=86_400.0),
    )


async def wait_until_blocked(calls: list[str], started: asyncio.Event) -> None:
    """Wait for one coalesced load to start, then let every caller join it."""
    await asyncio.wait_for(started.wait(), timeout=1.0)
    for _ in range(5):
        await asyncio.sleep(0)
    assert calls, "the source loader never started"


async def test_many_concurrent_identical_quote_calls_coalesce_then_hit_cache() -> None:
    clock = FakeClock()

    class BlockingSource(FakeSource):
        def __init__(self) -> None:
            super().__init__(now=clock)
            self.started = asyncio.Event()
            self.release = asyncio.Event()

        async def get_quote(self, symbol: str) -> Quote:
            self.calls.append(symbol)
            self.started.set()
            await self.release.wait()
            return make_quote(symbol, clock())

    source = BlockingSource()
    cache = new_cache(clock)

    tasks = [
        asyncio.create_task(quotes.get_quote(source, "ogdc", requested_at=clock(), cache=cache))
        for _ in range(CONCURRENT_CALLS)
    ]
    await wait_until_blocked(source.calls, source.started)
    assert source.calls == ["OGDC"]

    source.release.set()
    responses = await asyncio.gather(*tasks)

    assert all(response.ok for response in responses)
    assert all(response.quote is not None for response in responses)
    assert {response.quote.symbol for response in responses if response.quote} == {"OGDC"}
    assert source.calls == ["OGDC"]

    # After resolution every repeated call is a cache hit with no source work.
    for _ in range(5):
        repeat = await quotes.get_quote(source, " OGDC ", requested_at=clock(), cache=cache)
        assert repeat.ok and repeat.meta.cache is not None
        assert repeat.meta.cache.status.value == "hit"
    assert source.calls == ["OGDC"]


async def test_concurrent_calls_after_expiry_do_one_outage_attempt_and_serve_stale() -> None:
    clock = FakeClock()

    class FailingAfterReleaseSource(FakeSource):
        def __init__(self) -> None:
            super().__init__(now=clock)
            self.outage = False
            self.started = asyncio.Event()
            self.release = asyncio.Event()

        async def get_quote(self, symbol: str) -> Quote:
            self.calls.append(symbol)
            if not self.outage:
                return make_quote(symbol, clock())
            self.started.set()
            await self.release.wait()
            raise QuoteSourceError(ErrorKind.SOURCE_UNAVAILABLE, "portal down")

    source = FailingAfterReleaseSource()
    cache = new_cache(clock, ttl_seconds=120)

    warm = await quotes.get_quote(source, "OGDC", requested_at=clock(), cache=cache)
    assert warm.ok and warm.meta.cache is not None
    assert warm.meta.cache.status.value == "miss"
    clock.advance(300)
    source.outage = True

    tasks = [
        asyncio.create_task(quotes.get_quote(source, "OGDC", requested_at=clock(), cache=cache))
        for _ in range(CONCURRENT_CALLS)
    ]
    await wait_until_blocked(source.calls, source.started)
    assert source.calls == ["OGDC", "OGDC"]

    source.release.set()
    responses = await asyncio.gather(*tasks)

    assert all(response.ok for response in responses)
    for response in responses:
        assert response.quote is not None
        assert response.meta.cache is not None
        assert response.meta.cache.status.value == "stale"
        assert response.meta.cache.age_seconds == 300
        assert response.meta.is_stale is True
        assert "source outage" in (response.meta.freshness_note or "").lower()

    # One outage attempt served the whole concurrent burst.
    assert source.calls == ["OGDC", "OGDC"]


class Sleeper:
    def __init__(self) -> None:
        self.delays: list[float] = []

    async def __call__(self, delay: float) -> None:
        self.delays.append(delay)


class Jitter:
    def __init__(self, values: list[float]) -> None:
        self._values = iter(values)

    def __call__(self) -> float:
        return next(self._values)


def polite_source(sleeper: Sleeper, jitter: Jitter) -> PSXPortalSource:
    client = PoliteHttpClient(
        policy=HttpPolicy(max_attempts=3, backoff_base_seconds=0.5),
        sleep=sleeper,
        jitter=jitter,
    )
    return PSXPortalSource(http=client)


async def test_concurrent_429_429_200_retry_sequence_is_bounded_and_cached(
    respx_mock: respx.MockRouter,
) -> None:
    html = HTML_FIXTURE.read_text(encoding="utf-8")
    robots = respx_mock.get(ROBOTS_URL).mock(return_value=httpx.Response(404))
    company = respx_mock.get(COMPANY_URL).mock(
        side_effect=[
            httpx.Response(429),
            httpx.Response(429),
            httpx.Response(200, html=html),
        ]
    )
    clock = FakeClock()
    sleeper = Sleeper()
    source = polite_source(sleeper, Jitter([0.5, 0.5]))
    cache = new_cache(clock)

    tasks = [
        asyncio.create_task(quotes.get_quote(source, "OGDC", requested_at=clock(), cache=cache))
        for _ in range(CONCURRENT_CALLS)
    ]
    responses = await asyncio.gather(*tasks)

    assert all(response.ok for response in responses)
    assert all(response.quote is not None for response in responses)
    prices = {response.quote.price for response in responses if response.quote}
    assert all(price == pytest.approx(310.02) for price in prices)
    assert robots.call_count == 1
    assert company.call_count == 3
    # Full jitter 0.5 over a 0.5 s base: 0.25 s then 0.5 s, both under the cap.
    assert sleeper.delays == [0.25, 0.5]

    later = await quotes.get_quote(source, "OGDC", requested_at=clock(), cache=cache)

    assert later.ok and later.meta.cache is not None
    assert later.meta.cache.status.value == "hit"
    assert company.call_count == 3
    assert sleeper.delays == [0.25, 0.5]


async def test_direct_cache_concurrent_loads_coalesce_before_and_after_expiry() -> None:
    clock = FakeClock()
    cache = new_cache(clock)
    loads: list[int] = []
    release = asyncio.Event()

    async def first_load() -> str:
        loads.append(1)
        await release.wait()
        return "first"

    tasks = [
        asyncio.create_task(cache.fetch("key", cache.config.quote_ttl, first_load))
        for _ in range(CONCURRENT_CALLS)
    ]
    for _ in range(5):
        await asyncio.sleep(0)
    assert loads == [1]

    release.set()
    results = await asyncio.gather(*tasks)

    assert {result.value for result in results} == {"first"}
    assert {result.status.value for result in results} == {"miss"}
    assert loads == [1]

    clock.advance(121)

    async def refresh() -> str:
        loads.append(2)
        return "second"

    refreshed = await asyncio.gather(
        *(cache.fetch("key", cache.config.quote_ttl, refresh) for _ in range(CONCURRENT_CALLS))
    )

    assert {result.value for result in refreshed} == {"second"}
    assert {result.status.value for result in refreshed} == {"miss"}
    assert loads == [1, 2]

    hit = await cache.fetch("key", cache.config.quote_ttl, refresh)
    assert hit.value == "second"
    assert hit.status.value == "hit"
    assert loads == [1, 2]
