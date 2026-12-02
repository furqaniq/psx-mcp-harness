"""Offline tests for the PSX main-site market-summary cross-check source."""

from pathlib import Path

import httpx
import pytest
import respx
from bs4 import BeautifulSoup

from psx_mcp.errors import ErrorKind, QuoteSourceError
from psx_mcp.sources.market_summary import (
    MARKET_SUMMARY_URL,
    PSXMarketSummarySource,
    parse_market_summary,
)

FIXTURE = Path(__file__).parent.parent / "fixtures" / "psx_main_site" / "market_summary.html"

pytestmark = pytest.mark.usefixtures("allow_robots")


def load_html() -> str:
    return FIXTURE.read_text(encoding="utf-8")


def test_parse_market_summary_reads_symbol_rows_and_prices() -> None:
    snapshot = parse_market_summary(load_html())

    rows = {row.symbol: row for row in snapshot.rows}
    assert set(rows) == {"ABL", "AKBL", "BOP", "OGDC", "MARI", "AICL-DEC", "AIRLINK-DEC"}
    assert rows["OGDC"].price == pytest.approx(308.48)
    assert rows["OGDC"].previous_close == pytest.approx(308.78)
    assert rows["OGDC"].volume == 1_941_283
    assert snapshot.sector_tables == 3


def test_parse_market_summary_treats_a_blank_change_as_flat() -> None:
    soup = BeautifulSoup(load_html(), "html.parser")
    row = next(row for row in soup.find_all("tr") if row.find("td", attrs={"data-srip": "OGDC"}))
    change_cell = row.find_all("td")[6]
    change_cell.clear()

    snapshot = parse_market_summary(str(soup))

    ogdc = next(row for row in snapshot.rows if row.symbol == "OGDC")
    assert ogdc.change == 0.0
    assert ogdc.price == pytest.approx(308.48)


def test_parse_market_summary_requires_the_expected_headers() -> None:
    html = load_html().replace("<td>CURRENT</td>", "<td>PRICE</td>", 1)

    with pytest.raises(ValueError, match="header"):
        parse_market_summary(html)


def test_parse_market_summary_rejects_malformed_rows() -> None:
    soup = BeautifulSoup(load_html(), "html.parser")
    row = next(row for row in soup.find_all("tr") if row.find("td", attrs={"data-srip": "OGDC"}))
    cell = row.find_all("td")[-1]
    cell.decompose()

    with pytest.raises(ValueError, match="expected 8 cells"):
        parse_market_summary(str(soup))


def test_parse_market_summary_rejects_duplicate_symbols() -> None:
    soup = BeautifulSoup(load_html(), "html.parser")
    row = next(row for row in soup.find_all("tr") if row.find("td", attrs={"data-srip": "MARI"}))
    cell = row.find("td", attrs={"data-srip": True})
    assert cell is not None
    cell["data-srip"] = "OGDC"

    with pytest.raises(ValueError, match="duplicate"):
        parse_market_summary(str(soup))


async def test_source_fetches_and_parses_the_market_summary(
    respx_mock: respx.MockRouter,
) -> None:
    respx_mock.get(MARKET_SUMMARY_URL).mock(
        return_value=httpx.Response(
            200,
            html=load_html(),
            headers={"content-type": "text/html; charset=utf-8"},
        )
    )
    source = PSXMarketSummarySource()

    snapshot = await source.get_market_summary()
    await source.aclose()

    assert len(snapshot.rows) == 7


async def test_source_maps_a_missing_page_to_source_unavailable(
    respx_mock: respx.MockRouter,
) -> None:
    respx_mock.get(MARKET_SUMMARY_URL).mock(return_value=httpx.Response(404))
    source = PSXMarketSummarySource()

    with pytest.raises(QuoteSourceError) as raised:
        await source.get_market_summary()
    await source.aclose()

    assert raised.value.kind == ErrorKind.SOURCE_UNAVAILABLE


async def test_source_maps_unexpected_markup_to_parse_failure(
    respx_mock: respx.MockRouter,
) -> None:
    respx_mock.get(MARKET_SUMMARY_URL).mock(
        return_value=httpx.Response(200, html="<html><body>changed</body></html>")
    )
    source = PSXMarketSummarySource()

    with pytest.raises(QuoteSourceError) as raised:
        await source.get_market_summary()
    await source.aclose()

    assert raised.value.kind == ErrorKind.PARSE_FAILURE
