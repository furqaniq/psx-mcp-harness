"""Fixture-backed reliability suite exercising every implemented tool.

Each case runs the real FastMCP client and the real source parser over a
committed fixture. The suite is selected by ``pytest -m reliability`` and is
written to results JSON only when ``--reliability-results PATH`` is supplied.
"""

from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
import respx
from fastmcp import Client

from psx_mcp.harness import fixtures
from psx_mcp.harness.validators import (
    assert_coverage,
    validate_envelope,
    validate_financials_consistency,
    validate_financials_sanity,
    validate_financials_schema,
    validate_quote_consistency,
    validate_quote_sanity,
    validate_quote_schema,
    validate_search_consistency,
    validate_search_schema,
    validate_sector_consistency,
    validate_sector_list_consistency,
    validate_sector_list_schema,
    validate_sector_performance_sanity,
    validate_sector_performance_schema,
)
from psx_mcp.sectors import load_taxonomy
from psx_mcp.server import create_server
from psx_mcp.sources.company_financials import COMPANY_PAGE_URL
from psx_mcp.sources.kse100 import KSE100_URL, parse_kse100_snapshot
from psx_mcp.symbols import load_index

pytestmark = pytest.mark.usefixtures("allow_robots")

REQUESTED_AT = datetime(2026, 11, 27, 11, 54, tzinfo=UTC)
SECTOR = "COMMERCIAL BANKS"


def mock_company_page(
    respx_mock: respx.MockRouter,
    *,
    symbol: str = "OGDC",
    html: str | None = None,
) -> None:
    respx_mock.get(COMPANY_PAGE_URL.format(symbol=symbol)).mock(
        return_value=httpx.Response(
            200,
            html=fixtures.company_html() if html is None else html,
            headers={"content-type": "text/html; charset=utf-8"},
        )
    )


def mock_kse100_page(respx_mock: respx.MockRouter) -> None:
    respx_mock.get(KSE100_URL).mock(
        return_value=httpx.Response(
            200,
            html=fixtures.kse100_html(),
            headers={"content-type": "text/html; charset=utf-8"},
        )
    )


async def call_tool(tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    async with Client(create_server(clock=lambda: REQUESTED_AT)) as client:
        result = await client.call_tool(tool, arguments)
    assert result.structured_content is not None
    return result.structured_content


@pytest.mark.reliability(
    tool="get_quote",
    case="quote.schema",
    description="Quote payload matches the domain schema",
)
async def test_quote_schema(respx_mock: respx.MockRouter) -> None:
    mock_company_page(respx_mock)

    payload = await call_tool("get_quote", {"symbol": "OGDC"})

    validate_envelope(payload, payload_key="quote", expect_ok=True)
    validate_quote_schema(payload)


@pytest.mark.reliability(
    tool="get_quote",
    case="quote.sanity",
    description="Quote numeric values obey sanity bounds",
)
async def test_quote_sanity(respx_mock: respx.MockRouter) -> None:
    mock_company_page(respx_mock)

    payload = await call_tool("get_quote", {"symbol": "OGDC"})

    validate_quote_sanity(payload)


@pytest.mark.reliability(
    tool="get_quote",
    case="quote.consistency",
    description="Quote change and percent change agree with price and previous close",
)
async def test_quote_consistency(respx_mock: respx.MockRouter) -> None:
    mock_company_page(respx_mock)

    payload = await call_tool("get_quote", {"symbol": "ogdc"})

    validate_quote_consistency(payload, expected_symbol="OGDC")


@pytest.mark.reliability(
    tool="get_quote",
    case="quote.unknown_symbol",
    description="Unknown ticker returns a typed error, never a fabricated quote",
)
async def test_quote_unknown_symbol(respx_mock: respx.MockRouter) -> None:
    respx_mock.get(COMPANY_PAGE_URL.format(symbol="NOSUCH")).mock(return_value=httpx.Response(404))

    payload = await call_tool("get_quote", {"symbol": "NOSUCH"})

    validate_envelope(
        payload,
        payload_key="quote",
        expect_ok=False,
        expected_error_kind="unknown_symbol",
    )


@pytest.mark.reliability(
    tool="search_symbol",
    case="search.exact_ticker",
    description="An exact ticker ranks first with the strongest match tier",
)
async def test_search_exact_ticker() -> None:
    payload = await call_tool("search_symbol", {"query": "OGDC"})

    validate_envelope(payload, payload_key="results", expect_ok=True)
    validate_search_schema(payload)
    validate_search_consistency(payload, expected_query="OGDC")

    first = payload["results"][0]
    assert first["symbol"] == "OGDC"
    assert first["match_type"] == "exact_ticker"


@pytest.mark.reliability(
    tool="search_symbol",
    case="search.fuzzy_name",
    description="A misspelled company name resolves to the canonical ticker",
)
async def test_search_fuzzy_name() -> None:
    payload = await call_tool("search_symbol", {"query": "mezan bank"})

    validate_envelope(payload, payload_key="results", expect_ok=True)
    validate_search_schema(payload)
    validate_search_consistency(payload, expected_query="mezan bank")

    first = payload["results"][0]
    assert first["symbol"] == "MEBL"
    assert first["match_type"] == "fuzzy"


@pytest.mark.reliability(
    tool="search_symbol",
    case="search.unknown_empty",
    description="Unknown input returns an empty successful result, not a guessed ticker",
)
async def test_search_unknown_empty() -> None:
    payload = await call_tool("search_symbol", {"query": "zzzzqqq"})

    validate_envelope(payload, payload_key="results", expect_ok=True)
    validate_search_consistency(payload)

    assert payload["results"] == []
    assert payload["count"] == 0
    assert payload["error"] is None


@pytest.mark.reliability(
    tool="search_symbol",
    case="search.kse100_coverage",
    description="Every KSE-100 ticker resolves to itself with 100% coverage",
)
async def test_search_kse100_coverage() -> None:
    index = load_index()
    resolved = 0

    async with Client(create_server(clock=lambda: REQUESTED_AT)) as client:
        for entry in index.symbols:
            result = await client.call_tool("search_symbol", {"query": entry.symbol})
            payload = result.structured_content
            assert payload is not None
            results = payload["results"]
            if (
                results
                and results[0]["symbol"] == entry.symbol
                and results[0]["match_type"] == "exact_ticker"
            ):
                resolved += 1

    rate = assert_coverage(resolved, len(index.symbols), 1.0)
    assert rate == 1.0
    assert resolved == 100


@pytest.mark.reliability(
    tool="list_sectors",
    case="sectors.list_taxonomy",
    description="Sector list matches the complete canonical taxonomy",
)
async def test_sectors_list_taxonomy() -> None:
    payload = await call_tool("list_sectors", {})

    validate_envelope(payload, payload_key="sectors", expect_ok=True)
    validate_sector_list_schema(payload)
    validate_sector_list_consistency(payload)

    assert payload["count"] == 36
    assert payload["sectors"] == load_taxonomy().sectors


@pytest.mark.reliability(
    tool="get_sector_performance",
    case="sector.schema",
    description="Sector performance payload matches the domain schema",
)
async def test_sector_schema(respx_mock: respx.MockRouter) -> None:
    mock_kse100_page(respx_mock)

    payload = await call_tool("get_sector_performance", {"sector": SECTOR})

    validate_envelope(payload, payload_key="performance", expect_ok=True)
    validate_sector_performance_schema(payload)


@pytest.mark.reliability(
    tool="get_sector_performance",
    case="sector.aggregate_consistency",
    description="Sector counts, movers, and index-null notes agree with the KSE-100 fixture",
)
async def test_sector_aggregate_consistency(respx_mock: respx.MockRouter) -> None:
    mock_kse100_page(respx_mock)
    snapshot = parse_kse100_snapshot(fixtures.kse100_html())
    sector_symbols = {entry.symbol for entry in load_index().symbols if entry.sector == SECTOR}

    payload = await call_tool("get_sector_performance", {"sector": SECTOR})

    validate_sector_performance_sanity(payload)
    validate_sector_consistency(payload, sector=SECTOR, constituent_symbols=sector_symbols)

    performance = payload["performance"]
    assert performance["constituent_count"] == 14
    assert len(sector_symbols) == 14
    assert len(snapshot.constituents) == 100


@pytest.mark.reliability(
    tool="get_sector_performance",
    case="sector.unknown_sector",
    description="Unknown sector returns a typed error without fetching the index page",
)
async def test_sector_unknown_sector() -> None:
    payload = await call_tool("get_sector_performance", {"sector": "CRYPTO"})

    validate_envelope(
        payload,
        payload_key="performance",
        expect_ok=False,
        expected_error_kind="unknown_sector",
    )


@pytest.mark.reliability(
    tool="get_company_financials",
    case="financials.schema",
    description="Company financials payload matches the domain schema",
)
async def test_financials_schema(respx_mock: respx.MockRouter) -> None:
    mock_company_page(respx_mock)

    payload = await call_tool("get_company_financials", {"symbol": "OGDC"})

    validate_envelope(payload, payload_key="financials", expect_ok=True)
    validate_financials_schema(payload)


@pytest.mark.reliability(
    tool="get_company_financials",
    case="financials.pe_plausibility",
    description="P/E is null or within the plausible 0-500 range",
)
async def test_financials_pe_plausibility(respx_mock: respx.MockRouter) -> None:
    mock_company_page(respx_mock)

    payload = await call_tool("get_company_financials", {"symbol": "OGDC"})

    validate_financials_sanity(payload)

    pe_ratio = payload["financials"]["pe_ratio_ttm"]
    assert pe_ratio is None or 0.0 < pe_ratio <= 500.0


@pytest.mark.reliability(
    tool="get_company_financials",
    case="financials.nulls_have_reasons",
    description="Every null financial field carries a non-empty missing_fields reason",
)
async def test_financials_nulls_have_reasons(respx_mock: respx.MockRouter) -> None:
    mock_company_page(respx_mock)

    payload = await call_tool("get_company_financials", {"symbol": "OGDC"})

    validate_financials_consistency(payload)

    missing = {entry["field"]: entry["reason"] for entry in payload["financials"]["missing_fields"]}
    assert {"dividend_yield", "last_dividend", "book_value_per_share"} <= set(missing)
    assert all(reason for reason in missing.values())


@pytest.mark.reliability(
    tool="get_company_financials",
    case="financials.unknown_symbol",
    description="Unknown ticker returns a typed error, never defaulted financials",
)
async def test_financials_unknown_symbol(respx_mock: respx.MockRouter) -> None:
    respx_mock.get(COMPANY_PAGE_URL.format(symbol="NOSUCH")).mock(return_value=httpx.Response(404))

    payload = await call_tool("get_company_financials", {"symbol": "NOSUCH"})

    validate_envelope(
        payload,
        payload_key="financials",
        expect_ok=False,
        expected_error_kind="unknown_symbol",
    )


@pytest.mark.reliability(
    tool="list_sectors",
    case="envelope.disclaimer",
    description="Every successful response carries the not-investment-advice disclaimer",
)
async def test_envelope_disclaimer() -> None:
    payload = await call_tool("list_sectors", {})

    validate_envelope(payload, payload_key="sectors", expect_ok=True)

    disclaimer = payload["meta"]["disclaimer"]
    assert disclaimer["not_investment_advice"] is True
    assert disclaimer["data_may_be_delayed"] is True
