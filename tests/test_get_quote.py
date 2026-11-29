from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from fastmcp import Client

from psx_mcp.models import Quote, SourceRef
from psx_mcp.server import create_server
from psx_mcp.sources.base import QuoteSource
from psx_mcp.sources.http import PoliteHttpClient
from psx_mcp.sources.psx_portal import PSXPortalSource

pytestmark = pytest.mark.usefixtures("allow_robots")

COMPANY_URL = "https://dps.psx.com.pk/company"
HTML_FIXTURE = Path(__file__).parent.parent / "fixtures" / "psx_portal" / "company_OGDC.html"


async def _no_sleep(_: float) -> None:
    return None


def load_company_html() -> str:
    return HTML_FIXTURE.read_text(encoding="utf-8")


def mock_company_page(
    respx_mock: respx.MockRouter,
    html: str | None = None,
    symbol: str = "OGDC",
) -> None:
    body = load_company_html() if html is None else html
    respx_mock.get(f"{COMPANY_URL}/{symbol}").mock(
        return_value=httpx.Response(
            200,
            html=body,
            headers={"content-type": "text/html; charset=utf-8"},
        )
    )


async def call_quote(
    symbol: str,
    requested_at: datetime | None = None,
    quote_source: QuoteSource | None = None,
) -> dict[str, Any]:
    clock = None if requested_at is None else (lambda: requested_at)
    async with Client(create_server(quote_source=quote_source, clock=clock)) as client:
        result = await client.call_tool("get_quote", {"symbol": symbol})
    assert result.structured_content is not None
    return result.structured_content


async def test_quote_contains_canonical_fields(respx_mock: respx.MockRouter) -> None:
    mock_company_page(respx_mock)

    payload = await call_quote("OGDC")

    assert payload["ok"] is True
    quote = payload["quote"]
    assert quote["symbol"] == "OGDC"
    assert quote["name"] == "Oil & Gas Development Company Limited"
    assert quote["sector"] == "OIL & GAS EXPLORATION COMPANIES"
    assert quote["price"] == pytest.approx(310.02)
    assert quote["change"] == pytest.approx(-0.33)
    assert quote["change_percent"] == pytest.approx(-0.11)
    assert quote["open"] == pytest.approx(310.38)
    assert quote["high"] == pytest.approx(311.55)
    assert quote["low"] == pytest.approx(309.05)
    assert quote["volume"] == 1_209_498
    assert quote["previous_close"] == pytest.approx(310.35)
    assert quote["data_timestamp"] == "2026-11-27T16:49:00+05:00"


async def test_quote_metadata_reports_source_freshness_and_disclaimer(
    respx_mock: respx.MockRouter,
) -> None:
    mock_company_page(respx_mock)
    requested_at = datetime(2026, 11, 27, 11, 54, tzinfo=UTC)  # 16:54 PKT

    payload = await call_quote("ogdc", requested_at=requested_at)

    meta = payload["meta"]
    assert meta["source"] == {
        "name": "PSX Data Portal",
        "url": f"{COMPANY_URL}/OGDC",
    }
    assert meta["fetched_at"] == requested_at.isoformat().replace("+00:00", "Z")
    assert meta["data_timestamp"] == "2026-11-27T16:49:00+05:00"
    assert meta["data_age_seconds"] == 300
    assert meta["is_stale"] is False
    assert "current" in meta["freshness_note"]
    assert meta["disclaimer"]["not_investment_advice"] is True
    assert meta["disclaimer"]["data_may_be_delayed"] is True
    assert payload["quote"]["symbol"] == "OGDC"


async def test_empty_symbol_returns_typed_error_without_source_call() -> None:
    payload = await call_quote("   ")

    assert payload["ok"] is False
    assert payload["quote"] is None
    assert payload["error"]["kind"] == "unknown_symbol"


async def test_missing_company_page_returns_unknown_symbol(
    respx_mock: respx.MockRouter,
) -> None:
    respx_mock.get(f"{COMPANY_URL}/NOSUCH").mock(return_value=httpx.Response(404))

    payload = await call_quote("NOSUCH")

    assert payload["ok"] is False
    assert payload["quote"] is None
    assert payload["error"]["kind"] == "unknown_symbol"
    assert "NOSUCH" in payload["error"]["message"]
    assert payload["meta"]["data_timestamp"] is None
    assert payload["meta"]["disclaimer"]["not_investment_advice"] is True


async def test_page_without_quote_block_returns_unknown_symbol(
    respx_mock: respx.MockRouter,
) -> None:
    respx_mock.get(f"{COMPANY_URL}/NOSUCH").mock(
        return_value=httpx.Response(
            200,
            html="<html><body><h1>404 Not Found</h1></body></html>",
        )
    )

    payload = await call_quote("NOSUCH")

    assert payload["ok"] is False
    assert payload["quote"] is None
    assert payload["error"]["kind"] == "unknown_symbol"


async def test_page_for_a_different_symbol_is_not_attributed(
    respx_mock: respx.MockRouter,
) -> None:
    mock_company_page(respx_mock, symbol="NOSUCH")

    payload = await call_quote("NOSUCH")

    assert payload["ok"] is False
    assert payload["quote"] is None
    assert payload["error"]["kind"] == "unknown_symbol"


async def test_source_unavailable_returns_typed_error(respx_mock: respx.MockRouter) -> None:
    respx_mock.get(f"{COMPANY_URL}/OGDC").mock(side_effect=httpx.ConnectError("connection refused"))
    source = PSXPortalSource(http=PoliteHttpClient(sleep=_no_sleep, jitter=lambda: 0.0))

    payload = await call_quote("OGDC", quote_source=source)

    assert payload["ok"] is False
    assert payload["quote"] is None
    assert payload["error"]["kind"] == "source_unavailable"
    assert payload["error"]["message"]


async def test_missing_quote_field_returns_parse_failure(respx_mock: respx.MockRouter) -> None:
    ldcp_item = (
        '<div class="stats_item"><div class="stats_label">LDCP</div>'
        '<div class="stats_value">310.35</div></div>'
    )
    html = load_company_html().replace(ldcp_item, "")
    mock_company_page(respx_mock, html=html)

    payload = await call_quote("OGDC")

    assert payload["ok"] is False
    assert payload["quote"] is None
    assert payload["error"]["kind"] == "parse_failure"


async def test_unparseable_date_returns_parse_failure(respx_mock: respx.MockRouter) -> None:
    html = load_company_html().replace(
        "As of Fri, Nov 27, 2026 4:49 PM",
        "As of not a timestamp",
    )
    mock_company_page(respx_mock, html=html)

    payload = await call_quote("OGDC")

    assert payload["ok"] is False
    assert payload["quote"] is None
    assert payload["error"]["kind"] == "parse_failure"


async def test_old_quote_is_flagged_stale_with_note(respx_mock: respx.MockRouter) -> None:
    mock_company_page(respx_mock)
    requested_at = datetime(2026, 11, 29, 7, 0, tzinfo=UTC)

    payload = await call_quote("OGDC", requested_at=requested_at)

    meta = payload["meta"]
    assert meta["is_stale"] is True
    assert meta["data_age_seconds"] > 24 * 60 * 60
    assert "likely closed" in meta["freshness_note"]
    assert meta["data_timestamp"].startswith("2026-11-27T16:49:00")
    assert meta["fetched_at"] != meta["data_timestamp"]


async def test_output_uses_domain_fields_not_raw_page_markup(
    respx_mock: respx.MockRouter,
) -> None:
    mock_company_page(respx_mock)

    payload = await call_quote("OGDC")

    assert set(payload) == {"ok", "quote", "error", "meta"}
    assert set(payload["quote"]) == {
        "symbol",
        "name",
        "sector",
        "price",
        "change",
        "change_percent",
        "open",
        "high",
        "low",
        "volume",
        "previous_close",
        "data_timestamp",
    }
    serialized = str(payload)
    for markup in ("quote__", "stats_label", "change__value"):
        assert markup not in serialized


class _StubSource:
    def source_ref(self, symbol: str) -> SourceRef:
        return SourceRef(name="Stub Source", url=f"https://example.test/quote/{symbol}")

    async def get_quote(self, symbol: str) -> Quote:
        return Quote(
            symbol=symbol,
            name="Stub Limited",
            sector="TEST",
            price=10.0,
            change=0.5,
            change_percent=5.26,
            open=9.5,
            high=10.1,
            low=9.4,
            volume=100,
            previous_close=9.5,
            data_timestamp=datetime(2026, 11, 27, 11, 49, tzinfo=UTC),
        )


async def test_meta_reports_the_source_that_answered() -> None:
    async with Client(create_server(quote_source=_StubSource())) as client:
        result = await client.call_tool("get_quote", {"symbol": "TEST"})
    assert result.structured_content is not None

    assert result.structured_content["meta"]["source"] == {
        "name": "Stub Source",
        "url": "https://example.test/quote/TEST",
    }
