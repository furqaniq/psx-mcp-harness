import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import respx
from fastmcp import Client

from psx_mcp.cache import AsyncTTLCache, CacheConfig
from psx_mcp.errors import ErrorKind, QuoteSourceError
from psx_mcp.models import Quote, SourceRef
from psx_mcp.server import create_server
from psx_mcp.tools import quotes

pytestmark = pytest.mark.usefixtures("allow_robots")

T0 = datetime(2026, 11, 27, 11, 54, tzinfo=UTC)


class FakeClock:
    def __init__(self, now: datetime = T0) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def make_quote(symbol: str, at: datetime) -> Quote:
    return Quote(
        symbol=symbol,
        name=f"{symbol} Limited",
        sector="TEST",
        price=100.0,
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
    calls: list[str] = field(default_factory=list)

    def source_ref(self, symbol: str) -> SourceRef:
        return SourceRef(name="Fake Source", url=f"https://example.test/{symbol}")

    async def get_quote(self, symbol: str) -> Quote:
        self.calls.append(symbol)
        if self.failure is not None:
            raise self.failure
        return make_quote(symbol, self.now())


def new_cache(clock: FakeClock, ttl_seconds: float = 120.0) -> AsyncTTLCache:
    return AsyncTTLCache(
        clock=clock,
        config=CacheConfig(quote_ttl_seconds=ttl_seconds, fundamentals_ttl_seconds=86_400.0),
    )


async def test_first_request_is_a_miss_and_second_is_a_hit_within_ttl() -> None:
    clock = FakeClock()
    source = FakeSource(now=clock)
    cache = new_cache(clock)

    first = await quotes.get_quote(source, "ogdc", requested_at=clock(), cache=cache)
    clock.advance(60)
    second = await quotes.get_quote(source, " OGDC ", requested_at=clock(), cache=cache)

    assert first.ok and first.meta.cache is not None
    assert first.meta.cache.status.value == "miss"
    assert first.meta.cache.age_seconds == 0
    assert first.meta.cache.ttl_seconds == 120

    assert second.ok and second.meta.cache is not None
    assert second.meta.cache.status.value == "hit"
    assert second.meta.cache.age_seconds == 60
    assert source.calls == ["OGDC"]


async def test_expired_entry_is_refetched() -> None:
    clock = FakeClock()
    source = FakeSource(now=clock)
    cache = new_cache(clock, ttl_seconds=120)

    await quotes.get_quote(source, "OGDC", requested_at=clock(), cache=cache)
    clock.advance(121)
    refreshed = await quotes.get_quote(source, "OGDC", requested_at=clock(), cache=cache)

    assert refreshed.ok and refreshed.meta.cache is not None
    assert refreshed.meta.cache.status.value == "miss"
    assert source.calls == ["OGDC", "OGDC"]


@pytest.mark.parametrize("kind", [ErrorKind.SOURCE_UNAVAILABLE, ErrorKind.RATE_LIMITED])
async def test_stale_value_is_served_during_an_outage_with_a_stale_marker(
    kind: ErrorKind,
) -> None:
    clock = FakeClock()
    source = FakeSource(now=clock)
    cache = new_cache(clock, ttl_seconds=120)

    await quotes.get_quote(source, "OGDC", requested_at=clock(), cache=cache)
    clock.advance(300)
    source.failure = QuoteSourceError(kind, "portal down")

    served = await quotes.get_quote(source, "OGDC", requested_at=clock(), cache=cache)

    assert served.ok is True
    assert served.quote is not None
    assert served.error is None
    assert served.meta.cache is not None
    assert served.meta.cache.status.value == "stale"
    assert served.meta.cache.age_seconds == 300
    assert served.meta.is_stale is True
    assert "stale" in served.meta.freshness_note.lower()
    assert "source outage" in served.meta.freshness_note.lower()
    assert source.calls == ["OGDC", "OGDC"]


async def test_outage_without_a_cached_value_returns_a_typed_error() -> None:
    clock = FakeClock()
    source = FakeSource(
        now=clock,
        failure=QuoteSourceError(ErrorKind.SOURCE_UNAVAILABLE, "portal down"),
    )
    cache = new_cache(clock)

    failed = await quotes.get_quote(source, "OGDC", requested_at=clock(), cache=cache)

    assert failed.ok is False
    assert failed.quote is None
    assert failed.error is not None
    assert failed.error.kind is ErrorKind.SOURCE_UNAVAILABLE
    assert failed.meta.cache is None


@pytest.mark.parametrize("kind", [ErrorKind.UNKNOWN_SYMBOL, ErrorKind.PARSE_FAILURE])
async def test_non_outage_errors_do_not_serve_stale(kind: ErrorKind) -> None:
    clock = FakeClock()
    source = FakeSource(now=clock)
    cache = new_cache(clock)

    await quotes.get_quote(source, "OGDC", requested_at=clock(), cache=cache)
    clock.advance(300)
    source.failure = QuoteSourceError(kind, "not an outage")

    failed = await quotes.get_quote(source, "OGDC", requested_at=clock(), cache=cache)

    assert failed.ok is False
    assert failed.quote is None
    assert failed.error is not None
    assert failed.error.kind is kind


async def test_identical_concurrent_requests_share_one_upstream_fetch() -> None:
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
        asyncio.create_task(quotes.get_quote(source, symbol, requested_at=clock(), cache=cache))
        for symbol in ("OGDC", "ogdc", " OGDC ")
    ]
    await source.started.wait()
    for _ in range(5):
        await asyncio.sleep(0)
    assert source.calls == ["OGDC"]

    source.release.set()
    responses = await asyncio.gather(*tasks)

    assert all(response.ok for response in responses)
    assert {response.quote.symbol for response in responses if response.quote} == {"OGDC"}
    assert source.calls == ["OGDC"]


async def test_different_symbols_are_not_serialized_behind_each_other() -> None:
    clock = FakeClock()

    class BarrierSource(FakeSource):
        def __init__(self) -> None:
            super().__init__(now=clock)
            self.active = 0
            self.max_active = 0
            self.both_started = asyncio.Event()
            self.release = asyncio.Event()

        async def get_quote(self, symbol: str) -> Quote:
            self.calls.append(symbol)
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            if self.active >= 2:
                self.both_started.set()
            await self.release.wait()
            self.active -= 1
            return make_quote(symbol, clock())

    source = BarrierSource()
    cache = new_cache(clock)

    tasks = [
        asyncio.create_task(quotes.get_quote(source, symbol, requested_at=clock(), cache=cache))
        for symbol in ("OGDC", "HBL")
    ]
    await asyncio.wait_for(source.both_started.wait(), timeout=1.0)
    source.release.set()
    await asyncio.gather(*tasks)

    assert source.max_active == 2
    assert sorted(source.calls) == ["HBL", "OGDC"]


async def test_server_second_quote_request_is_served_from_cache(
    respx_mock: respx.MockRouter,
) -> None:
    html = (
        Path(__file__).parent.parent / "fixtures" / "psx_portal" / "company_OGDC.html"
    ).read_text(encoding="utf-8")
    company = respx_mock.get("https://dps.psx.com.pk/company/OGDC").mock(
        return_value=httpx.Response(200, html=html)
    )

    async with Client(create_server(clock=FakeClock())) as client:
        first = await client.call_tool("get_quote", {"symbol": "OGDC"})
        second = await client.call_tool("get_quote", {"symbol": "ogdc"})

    assert first.structured_content is not None
    assert second.structured_content is not None
    assert first.structured_content["meta"]["cache"]["status"] == "miss"
    assert second.structured_content["meta"]["cache"]["status"] == "hit"
    assert company.call_count == 1


def test_cache_config_defaults_and_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("PSX_MCP_QUOTE_TTL_SECONDS", "PSX_MCP_FUNDAMENTALS_TTL_SECONDS"):
        monkeypatch.delenv(name, raising=False)

    defaults = CacheConfig.from_env()
    assert defaults.quote_ttl_seconds == 120.0
    assert defaults.fundamentals_ttl_seconds == 86_400.0

    monkeypatch.setenv("PSX_MCP_QUOTE_TTL_SECONDS", "30")
    monkeypatch.setenv("PSX_MCP_FUNDAMENTALS_TTL_SECONDS", "3600")
    overridden = CacheConfig.from_env()
    assert overridden.quote_ttl_seconds == 30.0
    assert overridden.fundamentals_ttl_seconds == 3600.0


def test_cache_config_rejects_invalid_values(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PSX_MCP_QUOTE_TTL_SECONDS", "-1")
    with pytest.raises(ValueError):
        CacheConfig.from_env()

    monkeypatch.setenv("PSX_MCP_QUOTE_TTL_SECONDS", "soon")
    with pytest.raises(ValueError):
        CacheConfig.from_env()

    with pytest.raises(ValueError):
        CacheConfig(quote_ttl_seconds=-1)
    with pytest.raises(ValueError):
        CacheConfig(fundamentals_ttl_seconds=-1)
