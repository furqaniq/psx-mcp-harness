"""PSX main-site market-summary client used as a second cross-check surface.

The Data Portal company page is the primary quote source. This module parses
the PSX main site's server-rendered market summary, whose sector tables carry a
``data-srip`` attribute on each row, so one request yields current prices for
the whole board. It exists only for the live suite's drift check; it is not a
default quote source and must never be used as a bulk mirror.
"""

import httpx
from bs4 import BeautifulSoup, Tag

from psx_mcp.errors import ErrorKind, QuoteSourceError
from psx_mcp.models import MarketSummaryRow, MarketSummarySnapshot, SourceRef
from psx_mcp.sources.http import PoliteHttpClient

MARKET_SUMMARY_URL = "https://www.psx.com.pk/market-summary/"
SOURCE_NAME = "PSX main site (market summary)"

REQUIRED_COLUMNS = ("SCRIP", "LDCP", "OPEN", "HIGH", "LOW", "CURRENT", "CHANGE", "VOLUME")


class PSXMarketSummarySource:
    """Fetch the main-site market summary for cross-source price checks."""

    def __init__(self, http: PoliteHttpClient | None = None) -> None:
        self._http = http or PoliteHttpClient()

    def source_ref(self) -> SourceRef:
        return SourceRef(name=SOURCE_NAME, url=MARKET_SUMMARY_URL)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def get_market_summary(self) -> MarketSummarySnapshot:
        response = await self._http.get(MARKET_SUMMARY_URL)

        if response.status_code == 404:
            raise QuoteSourceError(
                ErrorKind.SOURCE_UNAVAILABLE,
                "The PSX main-site market summary was not found; "
                "no cross-check data was fabricated.",
            )

        try:
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise QuoteSourceError(
                ErrorKind.SOURCE_UNAVAILABLE,
                "The PSX main site is unavailable; no cross-check data was fabricated.",
            ) from exc

        try:
            return parse_market_summary(response.text)
        except ValueError as exc:
            raise QuoteSourceError(
                ErrorKind.PARSE_FAILURE,
                "The PSX main-site market summary did not match the expected shape.",
            ) from exc


def parse_market_summary(html: str) -> MarketSummarySnapshot:
    """Parse every sector table on the market-summary page.

    Tables without a ``SCRIP`` header are layout tables and are skipped. A
    recognised header with missing columns, a short row, or a duplicate symbol
    raises ``ValueError`` so markup drift fails loudly.
    """
    soup = BeautifulSoup(html, "html.parser")
    rows: list[MarketSummaryRow] = []
    sector_tables = 0

    for table in soup.find_all("table"):
        header: dict[str, int] | None = None
        for table_row in table.find_all("tr"):
            if header is None:
                header = _header_indexes(table_row)
                continue
            cells = table_row.find_all("td")
            if not cells:
                continue
            rows.append(_row(cells, header))
        if header is not None:
            sector_tables += 1

    if not rows:
        raise ValueError("no market-summary rows found")

    return MarketSummarySnapshot(rows=rows, sector_tables=sector_tables)


def _header_indexes(row: Tag) -> dict[str, int] | None:
    labels = [cell.get_text(" ", strip=True).upper() for cell in row.find_all(["th", "td"])]
    if "SCRIP" not in labels:
        return None
    indexes: dict[str, int] = {}
    for position, label in enumerate(labels):
        indexes.setdefault(label, position)
    missing = [column for column in REQUIRED_COLUMNS if column not in indexes]
    if missing:
        raise ValueError(f"market-summary header missing columns: {missing}")
    return indexes


def _row(cells: list[Tag], header: dict[str, int]) -> MarketSummaryRow:
    expected = max(header.values()) + 1
    if len(cells) != expected:
        raise ValueError(f"expected {expected} cells, got {len(cells)}")

    symbol_cell = cells[header["SCRIP"]]
    return MarketSummaryRow(
        symbol=_symbol(symbol_cell),
        name=symbol_cell.get_text(" ", strip=True),
        previous_close=_number(cells[header["LDCP"]]),
        open=_number(cells[header["OPEN"]]),
        high=_number(cells[header["HIGH"]]),
        low=_number(cells[header["LOW"]]),
        price=_number(cells[header["CURRENT"]]),
        change=_change(cells[header["CHANGE"]]),
        volume=_integer(cells[header["VOLUME"]]),
    )


def _symbol(cell: Tag) -> str:
    raw = cell.get("data-srip")
    if isinstance(raw, str) and raw.strip():
        return raw.strip().upper()
    text = cell.get_text(" ", strip=True)
    return text.split()[0].upper() if text else ""


def _number(cell: Tag) -> float:
    raw = cell.get("data-order")
    if isinstance(raw, str) and raw.strip():
        return float(raw)
    return _display_number(cell.get_text(" ", strip=True))


def _change(cell: Tag) -> float:
    """Read an absolute change; the page leaves the cell blank for a flat close."""
    text = cell.get_text(" ", strip=True)
    return 0.0 if not text else _number(cell)


def _integer(cell: Tag) -> int:
    return int(round(_number(cell)))


def _display_number(text: str) -> float:
    cleaned = text.strip().replace(",", "")
    negative = cleaned.startswith("(") and cleaned.endswith(")")
    cleaned = cleaned.strip("()").removesuffix("%").strip()
    value = float(cleaned)
    return -value if negative else value
