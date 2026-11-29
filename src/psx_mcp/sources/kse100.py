"""KSE-100 constituents source client.

PSX does not serve a usable per-sector index feed, so sector performance is
derived from the KSE-100 constituent table at :data:`KSE100_URL`. This module
is the only place that knows the page markup; callers receive a validated
:class:`~psx_mcp.models.KSE100Snapshot`.

The page has no live timestamp block in the captured response. Any timestamp
the page does publish through ``<time datetime=...>`` or an "As of" / "Last
updated" label is carried on the snapshot; otherwise the tool reports ``null``
rather than inventing one.
"""

import re
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup, Tag

from psx_mcp.errors import ErrorKind, QuoteSourceError
from psx_mcp.models import KSE100Constituent, KSE100Snapshot, SourceRef
from psx_mcp.sources.http import PoliteHttpClient

KSE100_URL = "https://dps.psx.com.pk/indices/KSE100"
SOURCE_NAME = "PSX Data Portal (KSE-100 constituents)"
PAKISTAN_TZ = ZoneInfo("Asia/Karachi")

REQUIRED_HEADERS = (
    "SYMBOL",
    "NAME",
    "LDCP",
    "CURRENT",
    "CHANGE",
    "CHANGE (%)",
    "IDX WTG (%)",
    "IDX POINT",
    "VOLUME",
    "FREEFLOAT (M)",
    "MARKET CAP (M)",
)

_AS_OF = re.compile(
    r"(?:as of|last updated:?)\s*"
    r"([A-Za-z]{3},?\s+[A-Za-z]{3}\s+\d{1,2},\s+\d{4}\s+\d{1,2}:\d{2}\s*[AP]M)",
    re.IGNORECASE,
)


class KSE100Source:
    """Fetch and parse the PSX KSE-100 constituents table."""

    def __init__(self, http: PoliteHttpClient | None = None) -> None:
        self._http = http or PoliteHttpClient()

    def source_ref(self) -> SourceRef:
        return SourceRef(name=SOURCE_NAME, url=KSE100_URL)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def get_kse100_snapshot(self) -> KSE100Snapshot:
        response = await self._http.get(KSE100_URL)

        if response.status_code == 404:
            raise QuoteSourceError(
                ErrorKind.SOURCE_UNAVAILABLE,
                "The PSX KSE-100 constituents page was not found; no sector data was fabricated.",
            )

        try:
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise QuoteSourceError(
                ErrorKind.SOURCE_UNAVAILABLE,
                "PSX Data Portal is unavailable; no sector data was fabricated.",
            ) from exc

        try:
            return parse_kse100_snapshot(response.text)
        except ValueError as exc:
            raise QuoteSourceError(
                ErrorKind.PARSE_FAILURE,
                "PSX KSE-100 constituents table did not match the expected shape.",
            ) from exc


def parse_kse100_snapshot(html: str) -> KSE100Snapshot:
    """Parse the KSE-100 page into typed rows, raising ``ValueError`` on drift."""
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table")
    if not isinstance(table, Tag):
        raise ValueError("missing KSE-100 table")

    headers = _headers(table)
    if headers != REQUIRED_HEADERS:
        raise ValueError(f"unexpected KSE-100 headers: {headers!r}")

    body = table.find("tbody")
    if not isinstance(body, Tag):
        raise ValueError("missing KSE-100 table body")

    constituents: list[KSE100Constituent] = []
    for row in body.find_all("tr"):
        cells = row.find_all("td")
        if len(cells) != len(REQUIRED_HEADERS):
            raise ValueError(f"expected {len(REQUIRED_HEADERS)} cells, got {len(cells)}")
        constituents.append(_constituent(cells))

    return KSE100Snapshot(constituents=constituents, page_timestamp=_page_timestamp(soup))


def _headers(table: Tag) -> tuple[str, ...]:
    head = table.find("thead")
    row = head.find("tr") if isinstance(head, Tag) else table.find("tr")
    if not isinstance(row, Tag):
        raise ValueError("missing KSE-100 header row")
    return tuple(cell.get_text(" ", strip=True) for cell in row.find_all("th"))


def _constituent(cells: list[Tag]) -> KSE100Constituent:
    symbol = _symbol(cells[0])
    return KSE100Constituent(
        symbol=symbol,
        name=cells[1].get_text(" ", strip=True),
        previous_close=_number(cells[2]),
        price=_number(cells[3]),
        change=_number(cells[4]),
        change_percent=_number(cells[5]),
        index_weight_percent=_number(cells[6]),
        index_points=_number(cells[7]),
        volume=_integer(cells[8]),
    )


def _symbol(cell: Tag) -> str:
    raw = cell.get("data-order")
    if isinstance(raw, str) and raw.strip():
        return raw.strip().upper()
    strong = cell.find("strong")
    text = (
        strong.get_text(" ", strip=True) if strong is not None else cell.get_text(" ", strip=True)
    )
    return text.split()[0].upper()


def _number(cell: Tag) -> float:
    raw = cell.get("data-order")
    if isinstance(raw, str) and raw.strip():
        return float(raw)
    return _display_number(cell.get_text(" ", strip=True))


def _integer(cell: Tag) -> int:
    return int(round(_number(cell)))


def _display_number(text: str) -> float:
    cleaned = text.strip().replace(",", "")
    negative = cleaned.startswith("(") and cleaned.endswith(")")
    cleaned = cleaned.strip("()").removesuffix("%").strip()
    value = float(cleaned)
    return -value if negative else value


def _page_timestamp(soup: BeautifulSoup) -> datetime | None:
    element = soup.find("time", attrs={"datetime": True})
    if isinstance(element, Tag):
        raw = element.get("datetime")
        if isinstance(raw, str) and raw.strip():
            parsed = datetime.fromisoformat(raw.strip())
            return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=PAKISTAN_TZ)

    match = _AS_OF.search(soup.get_text(" ", strip=True))
    if match is None:
        return None
    parsed = datetime.strptime(match.group(1), "%a, %b %d, %Y %I:%M %p")
    return parsed.replace(tzinfo=PAKISTAN_TZ)
