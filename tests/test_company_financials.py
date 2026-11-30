from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from bs4 import BeautifulSoup
from fastmcp import Client

from psx_mcp.cache import AsyncTTLCache, CacheConfig
from psx_mcp.errors import ErrorKind, QuoteSourceError
from psx_mcp.models import CompanyFinancials, SourceRef
from psx_mcp.server import create_server
from psx_mcp.sources.company_financials import (
    COMPANY_PAGE_URL,
    PSXFinancialsSource,
    parse_company_financials,
)
from psx_mcp.sources.http import PoliteHttpClient

pytestmark = pytest.mark.usefixtures("allow_robots")

HTML_FIXTURE = Path(__file__).parent.parent / "fixtures" / "psx_portal" / "company_OGDC.html"
REQUESTED_AT = datetime(2026, 11, 27, 11, 54, tzinfo=UTC)
PE_ITEM = (
    '<div class="stats_item"><div class="stats_label">P/E Ratio (TTM) **</div>'
    '<div class="stats_value">5.08</div></div>'
)
FINANCIALS_FIELDS = {
    "symbol",
    "name",
    "sector",
    "eps_ttm",
    "eps_ttm_basis",
    "eps_latest_quarter",
    "eps_latest_quarter_label",
    "eps_latest_annual",
    "eps_latest_annual_fiscal_year",
    "pe_ratio_ttm",
    "dividend_yield",
    "last_dividend",
    "market_cap",
    "market_cap_unit",
    "market_cap_note",
    "shares_outstanding",
    "book_value_per_share",
    "data_timestamp",
    "missing_fields",
}


class FakeClock:
    def __init__(self, now: datetime = REQUESTED_AT) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def load_html() -> str:
    return HTML_FIXTURE.read_text(encoding="utf-8")


def mock_company_page(
    respx_mock: respx.MockRouter,
    html: str | None = None,
    symbol: str = "OGDC",
) -> respx.Route:
    return respx_mock.get(COMPANY_PAGE_URL.format(symbol=symbol)).mock(
        return_value=httpx.Response(
            200,
            html=load_html() if html is None else html,
            headers={"content-type": "text/html; charset=utf-8"},
        )
    )


def remove_element(html: str, selector: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    element = soup.select_one(selector)
    assert element is not None, f"fixture did not contain {selector}"
    element.decompose()
    return str(soup)


async def call_financials(
    symbol: str,
    *,
    clock: FakeClock | None = None,
    source: Any | None = None,
    cache: AsyncTTLCache | None = None,
) -> dict[str, Any]:
    async with Client(create_server(clock=clock, financials_source=source, cache=cache)) as client:
        result = await client.call_tool("get_company_financials", {"symbol": symbol})
    assert result.structured_content is not None
    return result.structured_content


class StubFinancialsSource:
    def __init__(self, financials: CompanyFinancials) -> None:
        self.financials = financials
        self.calls = 0
        self.failure: QuoteSourceError | None = None

    def source_ref(self, symbol: str) -> SourceRef:
        return SourceRef(name="Stub financials source", url=f"https://example.test/{symbol}")

    async def get_financials(self, symbol: str) -> CompanyFinancials:
        self.calls += 1
        if self.failure is not None:
            raise self.failure
        return self.financials


def _missing_map(financials: CompanyFinancials) -> dict[str, str]:
    return {entry.field: entry.reason for entry in financials.missing_fields}


def test_parser_returns_canonical_financials_from_fixture() -> None:
    financials = parse_company_financials(load_html(), "OGDC")

    assert financials.symbol == "OGDC"
    assert financials.name == "Oil & Gas Development Company Limited"
    assert financials.sector == "OIL & GAS EXPLORATION COMPANIES"

    assert financials.eps_latest_annual == pytest.approx(56.35)
    assert financials.eps_latest_annual_fiscal_year == 2026
    assert financials.eps_latest_quarter == pytest.approx(13.60)
    assert financials.eps_latest_quarter_label == "Q1 2027"

    # FY2026 EPS - Q1 2026 EPS + Q1 2027 EPS = 56.35 - 8.91 + 13.60.
    assert financials.eps_ttm == pytest.approx(61.04)
    assert "FY2026" in financials.eps_ttm_basis
    assert "Q1 2026" in financials.eps_ttm_basis
    assert "Q1 2027" in financials.eps_ttm_basis
    assert "derived" in financials.eps_ttm_basis.lower()
    assert "not a psx-published" in financials.eps_ttm_basis.lower()

    assert financials.pe_ratio_ttm == pytest.approx(5.08)
    assert financials.market_cap == pytest.approx(1_333_373_822_570.0)
    assert financials.market_cap_unit == "PKR"
    assert "thousand" in financials.market_cap_note.lower()
    assert financials.shares_outstanding == 4_300_928_400

    assert financials.dividend_yield is None
    assert financials.last_dividend is None
    assert financials.book_value_per_share is None
    missing = _missing_map(financials)
    assert set(missing) >= {
        "dividend_yield",
        "last_dividend",
        "book_value_per_share",
    }
    assert all(reason for reason in missing.values())

    assert financials.data_timestamp is not None
    assert financials.data_timestamp.isoformat() == "2026-11-27T16:49:00+05:00"


def test_pe_ratio_is_plausible_or_explicitly_null() -> None:
    financials = parse_company_financials(load_html(), "OGDC")

    assert financials.pe_ratio_ttm is None or 0.0 <= financials.pe_ratio_ttm <= 500.0


def test_out_of_range_pe_is_null_with_reason() -> None:
    html = load_html().replace(PE_ITEM, PE_ITEM.replace(">5.08<", ">900.0<"))

    financials = parse_company_financials(html, "OGDC")

    assert financials.pe_ratio_ttm is None
    assert "500" in _missing_map(financials)["pe_ratio_ttm"]


def test_missing_pe_stat_is_null_with_reason() -> None:
    financials = parse_company_financials(load_html().replace(PE_ITEM, ""), "OGDC")

    assert financials.pe_ratio_ttm is None
    assert "pe_ratio_ttm" in _missing_map(financials)
    # The missing optional stat must not take down the rest of the page.
    assert financials.eps_ttm == pytest.approx(61.04)


def test_missing_quarterly_table_does_not_substitute_annual_eps() -> None:
    html = remove_element(load_html(), '.tabs__panel[data-name="Quarterly"]')

    financials = parse_company_financials(html, "OGDC")

    assert financials.eps_latest_annual == pytest.approx(56.35)
    assert financials.eps_latest_quarter is None
    assert financials.eps_ttm is None
    assert "not substituted" in financials.eps_ttm_basis.lower()
    missing = _missing_map(financials)
    assert "eps_latest_quarter" in missing
    assert "eps_ttm" in missing


def test_missing_annual_table_does_not_substitute_quarterly_eps() -> None:
    html = remove_element(load_html(), '.tabs__panel[data-name="Annual"]')

    financials = parse_company_financials(html, "OGDC")

    assert financials.eps_latest_annual is None
    assert financials.eps_latest_quarter == pytest.approx(13.60)
    assert financials.eps_ttm is None
    assert "cannot be derived" in financials.eps_ttm_basis.lower()
    missing = _missing_map(financials)
    assert "eps_latest_annual" in missing
    assert "eps_ttm" in missing


def test_missing_equity_panel_yields_null_market_cap_and_shares() -> None:
    html = remove_element(load_html(), "#equity")

    financials = parse_company_financials(html, "OGDC")

    assert financials.market_cap is None
    assert financials.shares_outstanding is None
    missing = _missing_map(financials)
    assert "market_cap" in missing
    assert "shares_outstanding" in missing
    assert financials.eps_ttm == pytest.approx(61.04)


async def test_tool_returns_full_schema_and_metadata(respx_mock: respx.MockRouter) -> None:
    mock_company_page(respx_mock)

    payload = await call_financials("ogdc", clock=FakeClock())

    assert set(payload) == {"ok", "financials", "error", "meta"}
    assert payload["ok"] is True
    assert payload["error"] is None
    financials = payload["financials"]
    assert set(financials) == FINANCIALS_FIELDS
    assert financials["symbol"] == "OGDC"
    assert financials["name"] == "Oil & Gas Development Company Limited"
    assert financials["sector"] == "OIL & GAS EXPLORATION COMPANIES"
    assert financials["eps_ttm"] == pytest.approx(61.04)
    assert financials["eps_latest_quarter"] == pytest.approx(13.60)
    assert financials["eps_latest_quarter_label"] == "Q1 2027"
    assert financials["eps_latest_annual"] == pytest.approx(56.35)
    assert financials["eps_latest_annual_fiscal_year"] == 2026
    assert financials["pe_ratio_ttm"] == pytest.approx(5.08)
    assert financials["dividend_yield"] is None
    assert financials["last_dividend"] is None
    assert financials["market_cap"] == pytest.approx(1_333_373_822_570.0)
    assert financials["shares_outstanding"] == 4_300_928_400
    assert financials["book_value_per_share"] is None

    meta = payload["meta"]
    assert meta["source"] == {
        "name": "PSX Data Portal (company financials)",
        "url": COMPANY_PAGE_URL.format(symbol="OGDC"),
    }
    assert meta["data_timestamp"] == "2026-11-27T16:49:00+05:00"
    assert meta["data_age_seconds"] == 300
    assert meta["cache"] == {"status": "miss", "age_seconds": 0, "ttl_seconds": 86_400}
    assert meta["disclaimer"]["not_investment_advice"] is True
    assert meta["disclaimer"]["data_may_be_delayed"] is True

    serialized = str(payload)
    for markup in ("quote__", "stats_label", "tbl__", "<td"):
        assert markup not in serialized


async def test_unknown_symbol_returns_typed_error(respx_mock: respx.MockRouter) -> None:
    respx_mock.get(COMPANY_PAGE_URL.format(symbol="NOSUCH")).mock(return_value=httpx.Response(404))

    payload = await call_financials("NOSUCH", clock=FakeClock())

    assert payload["ok"] is False
    assert payload["financials"] is None
    assert payload["error"]["kind"] == "unknown_symbol"
    assert "NOSUCH" in payload["error"]["message"]
    assert payload["meta"]["disclaimer"]["not_investment_advice"] is True


async def test_page_for_a_different_symbol_is_unknown_symbol(
    respx_mock: respx.MockRouter,
) -> None:
    mock_company_page(respx_mock, symbol="NOSUCH")

    payload = await call_financials("NOSUCH", clock=FakeClock())

    assert payload["ok"] is False
    assert payload["financials"] is None
    assert payload["error"]["kind"] == "unknown_symbol"


async def test_malformed_financial_value_returns_parse_failure(
    respx_mock: respx.MockRouter,
) -> None:
    html = load_html().replace(
        '<td class="right"><span class="">56.35</span></td>',
        '<td class="right"><span class="">not-a-number</span></td>',
    )
    mock_company_page(respx_mock, html=html)

    payload = await call_financials("OGDC", clock=FakeClock())

    assert payload["ok"] is False
    assert payload["financials"] is None
    assert payload["error"]["kind"] == "parse_failure"


async def test_page_without_company_block_returns_parse_failure(
    respx_mock: respx.MockRouter,
) -> None:
    mock_company_page(respx_mock, html="<html><body><h1>Maintenance</h1></body></html>")

    payload = await call_financials("OGDC", clock=FakeClock())

    assert payload["ok"] is False
    assert payload["financials"] is None
    assert payload["error"]["kind"] == "parse_failure"


async def test_source_unavailable_returns_typed_error(respx_mock: respx.MockRouter) -> None:
    respx_mock.get(COMPANY_PAGE_URL.format(symbol="OGDC")).mock(
        side_effect=httpx.ConnectError("connection refused")
    )
    source = PSXFinancialsSource(http=PoliteHttpClient(sleep=_no_sleep, jitter=lambda: 0.0))

    payload = await call_financials("OGDC", clock=FakeClock(), source=source)

    assert payload["ok"] is False
    assert payload["financials"] is None
    assert payload["error"]["kind"] == "source_unavailable"
    assert payload["error"]["message"]


async def test_financials_are_cached_with_the_fundamentals_ttl(
    respx_mock: respx.MockRouter,
) -> None:
    route = mock_company_page(respx_mock)
    clock = FakeClock()
    cache = AsyncTTLCache(
        clock=clock,
        config=CacheConfig(quote_ttl_seconds=120.0, fundamentals_ttl_seconds=86_400.0),
    )

    async with Client(create_server(clock=clock, cache=cache)) as client:
        first = await client.call_tool("get_company_financials", {"symbol": "OGDC"})
        clock.advance(3_600)
        second = await client.call_tool("get_company_financials", {"symbol": "OGDC"})

    assert first.structured_content is not None
    assert second.structured_content is not None
    assert first.structured_content["meta"]["cache"] == {
        "status": "miss",
        "age_seconds": 0,
        "ttl_seconds": 86_400,
    }
    assert second.structured_content["meta"]["cache"] == {
        "status": "hit",
        "age_seconds": 3_600,
        "ttl_seconds": 86_400,
    }
    assert route.call_count == 1


async def test_stale_financials_are_served_during_a_source_outage() -> None:
    financials = parse_company_financials(load_html(), "OGDC")
    source = StubFinancialsSource(financials)
    clock = FakeClock()
    cache = AsyncTTLCache(
        clock=clock,
        config=CacheConfig(quote_ttl_seconds=120.0, fundamentals_ttl_seconds=86_400.0),
    )

    async with Client(create_server(clock=clock, cache=cache, financials_source=source)) as client:
        first = await client.call_tool("get_company_financials", {"symbol": "OGDC"})
        clock.advance(90_000)
        source.failure = QuoteSourceError(ErrorKind.SOURCE_UNAVAILABLE, "portal down")
        served = await client.call_tool("get_company_financials", {"symbol": "OGDC"})

    assert first.structured_content is not None
    assert served.structured_content is not None
    assert served.structured_content["ok"] is True
    assert served.structured_content["financials"]["eps_ttm"] == pytest.approx(61.04)
    meta = served.structured_content["meta"]
    assert meta["cache"]["status"] == "stale"
    assert meta["cache"]["age_seconds"] == 90_000
    assert meta["is_stale"] is True
    assert "source outage" in meta["freshness_note"].lower()
    assert source.calls == 2


async def test_injected_financials_source_answers_and_is_replaceable() -> None:
    financials = parse_company_financials(load_html(), "OGDC").model_copy(update={"symbol": "TEST"})
    source = StubFinancialsSource(financials)

    payload = await call_financials("TEST", clock=FakeClock(), source=source)

    assert payload["ok"] is True
    assert payload["meta"]["source"] == {
        "name": "Stub financials source",
        "url": "https://example.test/TEST",
    }
    assert source.calls == 1


async def _no_sleep(_: float) -> None:
    return None
