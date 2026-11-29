import asyncio
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from fastmcp import Client

from psx_mcp.cache import AsyncTTLCache, CacheConfig
from psx_mcp.errors import ErrorKind, QuoteSourceError
from psx_mcp.models import (
    KSE100Constituent,
    KSE100Snapshot,
    SourceRef,
    SymbolEntry,
    SymbolIndex,
    SymbolIndexSources,
)
from psx_mcp.sectors import load_taxonomy
from psx_mcp.server import create_server
from psx_mcp.sources.kse100 import KSE100_URL, parse_kse100_snapshot
from psx_mcp.symbols import load_index
from psx_mcp.tools.sectors import compute_sector_performance, get_sector_performance

pytestmark = pytest.mark.usefixtures("allow_robots")

HTML_FIXTURE = Path(__file__).parent.parent / "fixtures" / "psx_portal" / "kse100.html"
REQUESTED_AT = datetime(2026, 11, 29, 8, 0, tzinfo=UTC)


class FakeClock:
    def __init__(self, now: datetime = REQUESTED_AT) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def load_html() -> str:
    return HTML_FIXTURE.read_text(encoding="utf-8")


def mock_kse100_page(respx_mock: respx.MockRouter, html: str | None = None) -> respx.Route:
    return respx_mock.get(KSE100_URL).mock(
        return_value=httpx.Response(
            200,
            html=load_html() if html is None else html,
            headers={"content-type": "text/html; charset=utf-8"},
        )
    )


async def call_sector_performance(
    sector: str,
    *,
    clock: FakeClock | None = None,
    source: Any | None = None,
    cache: AsyncTTLCache | None = None,
) -> dict[str, Any]:
    server_clock = None if clock is None else clock
    async with Client(
        create_server(clock=server_clock, cache=cache, sector_source=source)
    ) as client:
        result = await client.call_tool("get_sector_performance", {"sector": sector})
    assert result.structured_content is not None
    return result.structured_content


class StubSectorSource:
    def __init__(self, snapshot: KSE100Snapshot) -> None:
        self.snapshot = snapshot
        self.calls = 0
        self.failure: QuoteSourceError | None = None

    def source_ref(self) -> SourceRef:
        return SourceRef(name="Stub KSE-100 source", url="https://example.test/kse100")

    async def get_kse100_snapshot(self) -> KSE100Snapshot:
        self.calls += 1
        if self.failure is not None:
            raise self.failure
        return self.snapshot


def test_parser_returns_typed_rows_and_handles_symbol_badges() -> None:
    snapshot = parse_kse100_snapshot(load_html())

    assert len(snapshot.constituents) == 100
    assert snapshot.page_timestamp is None
    assert len({row.symbol for row in snapshot.constituents}) == 100

    by_symbol = {row.symbol: row for row in snapshot.constituents}
    abl = by_symbol["ABL"]
    assert abl.name == "Allied Bank Limited"
    assert abl.previous_close == pytest.approx(171.19)
    assert abl.price == pytest.approx(170.69)
    assert abl.change == pytest.approx(-0.50)
    assert abl.change_percent == pytest.approx(-0.292)
    assert abl.index_weight_percent == pytest.approx(0.40)
    assert abl.index_points == pytest.approx(-2.0637)
    assert abl.volume == 22_268

    # The row cell also renders an ex-dividend badge; the ticker must stay clean.
    assert by_symbol["IMAGE"].symbol == "IMAGE"
    assert by_symbol["SNGP"].symbol == "SNGP"


def test_compute_counts_sorts_movers_and_rounds() -> None:
    performance = compute_sector_performance(
        "COMMERCIAL BANKS", parse_kse100_snapshot(load_html()), load_index()
    )

    assert performance is not None
    assert performance.sector == "COMMERCIAL BANKS"
    assert performance.constituent_count == 14
    assert performance.advancers == 4
    assert performance.decliners == 10
    assert performance.unchanged == 0
    assert performance.advancers + performance.decliners + performance.unchanged == 14
    assert performance.weighted_change_percent == pytest.approx(-0.27)
    assert performance.weighting_method == "index_weight"
    assert performance.contribution_points == pytest.approx(-147.26)
    assert performance.total_volume == 21_752_792

    assert [mover.symbol for mover in performance.top_gainers] == ["MCB", "BAHL", "HBL"]
    assert [mover.symbol for mover in performance.top_losers] == ["BML", "BOP", "AKBL"]
    assert all(mover.change_percent > 0 for mover in performance.top_gainers)
    assert all(mover.change_percent < 0 for mover in performance.top_losers)

    top = performance.top_gainers[0]
    assert top.name == "MCB Bank Limited"
    assert top.price == pytest.approx(405.62)
    assert top.change == pytest.approx(0.62)
    assert top.change_percent == pytest.approx(0.15)

    assert performance.index_value is None
    assert performance.index_change is None
    assert performance.index_change_percent is None
    assert "does not" in performance.index_level_note.lower()
    assert "index level" in performance.index_level_note.lower()


def _test_index(*symbols: str) -> SymbolIndex:
    return SymbolIndex(
        version="test",
        captured_at=datetime(2026, 1, 1, tzinfo=UTC),
        row_count=len(symbols),
        sources=SymbolIndexSources(
            constituents="https://example.test/indices/KSE100",
            sectors="https://example.test/company/<SYMBOL>",
        ),
        symbols=[
            SymbolEntry(symbol=symbol, name=f"{symbol} Limited", sector="TEST")
            for symbol in symbols
        ],
    )


def _constituent(
    symbol: str, change: float, change_percent: float, weight: float
) -> KSE100Constituent:
    return KSE100Constituent(
        symbol=symbol,
        name=f"{symbol} Limited",
        previous_close=100.0,
        price=100.0 + change,
        change=change,
        change_percent=change_percent,
        index_weight_percent=weight,
        index_points=change / 10,
        volume=1_000,
    )


def test_ties_break_by_symbol_and_zero_weights_use_simple_average() -> None:
    snapshot = KSE100Snapshot(
        constituents=[
            _constituent("ZZZB", 1.0, 1.0, 0.0),
            _constituent("ZZZA", 1.0, 1.0, 0.0),
            _constituent("ZZZC", -0.5, -0.5, 0.0),
        ]
    )

    performance = compute_sector_performance("TEST", snapshot, _test_index("ZZZA", "ZZZB", "ZZZC"))

    assert performance is not None
    assert [mover.symbol for mover in performance.top_gainers] == ["ZZZA", "ZZZB"]
    assert [mover.symbol for mover in performance.top_losers] == ["ZZZC"]
    assert performance.weighting_method == "simple_average"
    assert performance.weighted_change_percent == pytest.approx(0.50)
    assert "simple average" in performance.calculation_note.lower()


def test_every_sector_only_uses_its_own_constituents() -> None:
    snapshot = parse_kse100_snapshot(load_html())
    index = load_index()
    expected_counts = Counter(entry.sector for entry in index.symbols)
    symbols_by_sector: dict[str | None, set[str]] = {}
    for entry in index.symbols:
        symbols_by_sector.setdefault(entry.sector, set()).add(entry.symbol)

    for sector in load_taxonomy().sectors:
        performance = compute_sector_performance(sector, snapshot, index)

        assert performance is not None, sector
        assert performance.constituent_count == expected_counts[sector]
        assert (
            performance.advancers + performance.decliners + performance.unchanged
            == performance.constituent_count
        )
        movers = performance.top_gainers + performance.top_losers
        assert {mover.symbol for mover in movers} <= symbols_by_sector[sector]
        assert all(mover.change_percent >= 0 for mover in performance.top_gainers)
        assert all(mover.change_percent <= 0 for mover in performance.top_losers)


async def test_tool_returns_schema_and_metadata(respx_mock: respx.MockRouter) -> None:
    mock_kse100_page(respx_mock)

    payload = await call_sector_performance("commercial banks")

    assert set(payload) == {"ok", "performance", "error", "meta"}
    assert payload["ok"] is True
    assert payload["error"] is None
    performance = payload["performance"]
    assert set(performance) == {
        "sector",
        "constituent_count",
        "advancers",
        "decliners",
        "unchanged",
        "weighted_change_percent",
        "weighting_method",
        "contribution_points",
        "total_volume",
        "index_value",
        "index_change",
        "index_change_percent",
        "index_level_note",
        "calculation_note",
        "top_gainers",
        "top_losers",
    }
    assert performance["sector"] == "COMMERCIAL BANKS"
    assert performance["constituent_count"] == 14
    assert performance["weighted_change_percent"] == pytest.approx(-0.27)
    assert performance["contribution_points"] == pytest.approx(-147.26)
    assert performance["index_value"] is None
    assert performance["index_change"] is None
    assert performance["index_change_percent"] is None

    meta = payload["meta"]
    assert meta["source"] == {
        "name": "PSX Data Portal (KSE-100 constituents)",
        "url": KSE100_URL,
    }
    assert meta["data_timestamp"] is None
    assert meta["data_age_seconds"] is None
    assert meta["is_stale"] is None
    assert "timestamp" in meta["freshness_note"].lower()
    assert meta["cache"]["status"] == "miss"
    assert meta["cache"]["ttl_seconds"] == 120
    assert meta["disclaimer"]["not_investment_advice"] is True
    assert meta["disclaimer"]["data_may_be_delayed"] is True

    serialized = str(payload)
    for markup in ("tbl__", "data-order", "change__text", "<td"):
        assert markup not in serialized


@pytest.mark.parametrize(
    "query",
    [
        "FOOD & PERSONAL CARE PRODUCTS",
        "food and personal care products",
        "  Food &  Personal Care Products  ",
    ],
)
async def test_sector_names_are_canonicalized(respx_mock: respx.MockRouter, query: str) -> None:
    mock_kse100_page(respx_mock)

    payload = await call_sector_performance(query)

    assert payload["ok"] is True
    assert payload["performance"]["sector"] == "FOOD & PERSONAL CARE PRODUCTS"


async def test_unknown_sector_returns_typed_error_without_fetch() -> None:
    with respx.mock(assert_all_called=False) as router:
        payload = await call_sector_performance("CRYPTO")

    assert payload["ok"] is False
    assert payload["performance"] is None
    assert payload["error"]["kind"] == "unknown_sector"
    assert "list_sectors" in payload["error"]["message"]
    assert router.calls == []


async def test_known_sector_without_constituents_is_a_typed_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = parse_kse100_snapshot(load_html())
    source = StubSectorSource(snapshot)
    empty_index = _test_index("OGDC")

    monkeypatch.setattr("psx_mcp.tools.sectors.load_index", lambda: empty_index)

    payload = await call_sector_performance("COMMERCIAL BANKS", source=source)

    assert payload["ok"] is False
    assert payload["performance"] is None
    assert payload["error"]["kind"] == "empty_sector"
    assert "no kse-100 constituents" in payload["error"]["message"].lower()
    assert source.calls == 1


async def test_cached_table_serves_later_requests_with_quote_ttl(
    respx_mock: respx.MockRouter,
) -> None:
    route = mock_kse100_page(respx_mock)
    clock = FakeClock()
    cache = AsyncTTLCache(
        clock=clock,
        config=CacheConfig(quote_ttl_seconds=120.0, fundamentals_ttl_seconds=86_400.0),
    )

    async with Client(create_server(clock=clock, cache=cache)) as client:
        first = await client.call_tool("get_sector_performance", {"sector": "COMMERCIAL BANKS"})
        clock.advance(60)
        second = await client.call_tool("get_sector_performance", {"sector": "FERTILIZER"})

    assert first.structured_content is not None
    assert second.structured_content is not None
    assert first.structured_content["meta"]["cache"] == {
        "status": "miss",
        "age_seconds": 0,
        "ttl_seconds": 120,
    }
    assert second.structured_content["meta"]["cache"] == {
        "status": "hit",
        "age_seconds": 60,
        "ttl_seconds": 120,
    }
    assert route.call_count == 1


async def test_stale_table_is_served_during_a_source_outage() -> None:
    snapshot = parse_kse100_snapshot(load_html())
    source = StubSectorSource(snapshot)
    clock = FakeClock()
    cache = AsyncTTLCache(
        clock=clock,
        config=CacheConfig(quote_ttl_seconds=120.0, fundamentals_ttl_seconds=86_400.0),
    )

    async with Client(create_server(clock=clock, cache=cache, sector_source=source)) as client:
        first = await client.call_tool("get_sector_performance", {"sector": "COMMERCIAL BANKS"})
        clock.advance(300)
        source.failure = QuoteSourceError(ErrorKind.SOURCE_UNAVAILABLE, "portal down")
        served = await client.call_tool("get_sector_performance", {"sector": "COMMERCIAL BANKS"})

    assert first.structured_content is not None
    assert served.structured_content is not None
    assert served.structured_content["ok"] is True
    assert served.structured_content["performance"]["constituent_count"] == 14
    meta = served.structured_content["meta"]
    assert meta["cache"]["status"] == "stale"
    assert meta["cache"]["age_seconds"] == 300
    assert meta["is_stale"] is True
    assert "source outage" in meta["freshness_note"].lower()
    assert source.calls == 2


async def test_concurrent_sector_requests_share_one_table_fetch() -> None:
    snapshot = parse_kse100_snapshot(load_html())
    clock = FakeClock()
    cache = AsyncTTLCache(
        clock=clock,
        config=CacheConfig(quote_ttl_seconds=120.0, fundamentals_ttl_seconds=86_400.0),
    )

    class BlockingSource(StubSectorSource):
        def __init__(self) -> None:
            super().__init__(snapshot)
            self.started = asyncio.Event()
            self.release = asyncio.Event()

        async def get_kse100_snapshot(self) -> KSE100Snapshot:
            self.calls += 1
            self.started.set()
            await self.release.wait()
            return self.snapshot

    source = BlockingSource()
    tasks = [
        asyncio.create_task(
            get_sector_performance(source, sector, requested_at=clock(), cache=cache)
        )
        for sector in ("COMMERCIAL BANKS", "FERTILIZER")
    ]
    await source.started.wait()
    for _ in range(5):
        await asyncio.sleep(0)
    assert source.calls == 1

    source.release.set()
    responses = await asyncio.gather(*tasks)

    assert all(response.ok for response in responses)
    assert {response.performance.sector for response in responses if response.performance} == {
        "COMMERCIAL BANKS",
        "FERTILIZER",
    }
    assert source.calls == 1


async def test_malformed_table_returns_parse_failure(respx_mock: respx.MockRouter) -> None:
    mock_kse100_page(respx_mock, html="<html><body><h1>Maintenance</h1></body></html>")

    payload = await call_sector_performance("COMMERCIAL BANKS")

    assert payload["ok"] is False
    assert payload["performance"] is None
    assert payload["error"]["kind"] == "parse_failure"
