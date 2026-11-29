"""PSX Data Portal source client.

The portal is an unofficial, unstable data source. This module is the only
place that knows its URLs and server-rendered HTML structure; callers receive
validated :class:`~psx_mcp.models.Quote` objects.
"""

import re
from datetime import datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup, Tag
from pydantic import ValidationError

from psx_mcp.errors import ErrorKind, QuoteSourceError
from psx_mcp.models import Quote, SourceRef

COMPANY_PAGE_URL = "https://dps.psx.com.pk/company/{symbol}"
SOURCE_NAME = "PSX Data Portal"
USER_AGENT = "psx-mcp/0.1 (+https://github.com/furqaniq/psx-mcp-harness)"
PAKISTAN_TZ = ZoneInfo("Asia/Karachi")
_REQUIRED_STATS = ("OPEN", "HIGH", "LOW", "VOLUME", "LDCP")


class PSXPortalSource:
    """Fetch quotes from the PSX Data Portal's server-rendered company page."""

    def source_ref(self, symbol: str) -> SourceRef:
        return SourceRef(name=SOURCE_NAME, url=_page_url(symbol))

    async def get_quote(self, symbol: str) -> Quote:
        normalized = symbol.strip().upper()
        url = _page_url(normalized)
        try:
            async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
                response = await client.get(
                    url,
                    headers={"User-Agent": USER_AGENT, "Accept": "text/html"},
                )
        except httpx.HTTPError as exc:
            raise QuoteSourceError(
                ErrorKind.SOURCE_UNAVAILABLE,
                "PSX Data Portal is unavailable; no quote was fabricated.",
            ) from exc

        if response.status_code == 404:
            raise _unknown_symbol(normalized)

        try:
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise QuoteSourceError(
                ErrorKind.SOURCE_UNAVAILABLE,
                "PSX Data Portal is unavailable; no quote was fabricated.",
            ) from exc

        return _parse_quote_page(response.text, normalized)


def _page_url(symbol: str) -> str:
    return COMPANY_PAGE_URL.format(symbol=quote(symbol.strip().upper(), safe=""))


def _unknown_symbol(symbol: str) -> QuoteSourceError:
    return QuoteSourceError(
        ErrorKind.UNKNOWN_SYMBOL,
        f"Symbol {symbol!r} was not found on the PSX Data Portal.",
    )


def _parse_quote_page(html: str, symbol: str) -> Quote:
    soup = BeautifulSoup(html, "html.parser")
    details = soup.select_one(".quote__details")
    if details is None:
        raise _unknown_symbol(symbol)

    title = soup.title.get_text(" ", strip=True) if soup.title is not None else ""
    if title.partition(" - ")[0].strip().upper() != symbol:
        raise _unknown_symbol(symbol)

    try:
        stats = _quote_stats(soup)
        return Quote(
            symbol=symbol,
            name=_text(details, ".quote__name"),
            sector=_text(details, ".quote__sector span"),
            price=_money(_text(details, ".quote__close")),
            change=_money(_text(details, ".change__value")),
            change_percent=_percent(_text(details, ".change__percent")),
            open=_money(stats["OPEN"]),
            high=_money(stats["HIGH"]),
            low=_money(stats["LOW"]),
            volume=_count(stats["VOLUME"]),
            previous_close=_money(stats["LDCP"]),
            data_timestamp=_data_timestamp(_text(details, ".quote__date")),
        )
    except (KeyError, ValueError, ValidationError) as exc:
        raise QuoteSourceError(
            ErrorKind.PARSE_FAILURE,
            "PSX Data Portal quote block did not match the expected shape.",
        ) from exc


def _quote_stats(soup: BeautifulSoup) -> dict[str, str]:
    panel = soup.select_one('.quote__stats .tabs__panel[data-name="REG"]')
    if panel is None:
        raise ValueError("missing regular-market stats panel")

    stats: dict[str, str] = {}
    for item in panel.select(".stats_item"):
        label = item.select_one(".stats_label")
        value = item.select_one(".stats_value")
        if label is not None and value is not None:
            stats[label.get_text(" ", strip=True).upper()] = value.get_text(" ", strip=True)

    return {name: stats[name] for name in _REQUIRED_STATS}


def _text(root: Tag | BeautifulSoup, selector: str) -> str:
    element = root.select_one(selector)
    if element is None:
        raise ValueError(f"missing {selector}")
    text = element.get_text(" ", strip=True)
    if not text:
        raise ValueError(f"empty {selector}")
    return text


def _money(text: str) -> float:
    return float(re.sub(r"^Rs\.?\s*", "", text).replace(",", "").strip())


def _percent(text: str) -> float:
    return float(text.strip().strip("()").removesuffix("%").replace(",", "").strip())


def _count(text: str) -> int:
    return int(text.replace(",", "").strip())


def _data_timestamp(text: str) -> datetime:
    cleaned = text.strip()
    if cleaned.startswith("^"):
        cleaned = cleaned[1:].strip()
    if cleaned.lower().startswith("as of "):
        cleaned = cleaned[len("as of ") :].strip()
    return datetime.strptime(cleaned, "%a, %b %d, %Y %I:%M %p").replace(tzinfo=PAKISTAN_TZ)
