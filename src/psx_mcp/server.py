"""FastMCP server entrypoint."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated

from fastmcp import FastMCP
from pydantic import Field

from psx_mcp.cache import AsyncTTLCache
from psx_mcp.models import (
    QuoteResponse,
    SectorListResponse,
    SectorPerformanceResponse,
    SymbolSearchResponse,
)
from psx_mcp.sources.base import QuoteSource, SectorSource
from psx_mcp.sources.kse100 import KSE100Source
from psx_mcp.sources.psx_portal import PSXPortalSource
from psx_mcp.tools import quotes, search, sectors


def create_server(
    quote_source: QuoteSource | None = None,
    clock: Callable[[], datetime] | None = None,
    cache: AsyncTTLCache | None = None,
    sector_source: SectorSource | None = None,
) -> FastMCP:
    """Build the MCP server, optionally with injected sources, clock, and cache."""
    now = clock or (lambda: datetime.now(UTC))
    source = quote_source or PSXPortalSource()
    sector_client = sector_source or KSE100Source()
    quote_cache = cache if cache is not None else AsyncTTLCache(clock=now)

    @asynccontextmanager
    async def lifespan(_: FastMCP) -> AsyncIterator[dict[str, object]]:
        try:
            yield {}
        finally:
            closed: set[int] = set()
            for target in (source, sector_client):
                if id(target) in closed:
                    continue
                closed.add(id(target))
                close = getattr(target, "aclose", None)
                if callable(close):
                    await close()

    mcp = FastMCP("psx-mcp", lifespan=lifespan)

    @mcp.tool
    async def get_quote(
        symbol: Annotated[
            str,
            Field(description="PSX ticker symbol, e.g. OGDC or HBL (case-insensitive)."),
        ],
    ) -> QuoteResponse:
        """Return the last-session quote for one PSX symbol.

        Successful responses include price, change, percent change, OHLC,
        volume, the source's data timestamp, a freshness note, cache status,
        and the not-investment-advice disclaimer. Failures return ``ok=false``
        with a machine-readable ``error.kind`` (unknown_symbol,
        source_unavailable, rate_limited, robots_denied, or parse_failure)
        instead of a fabricated quote.
        """
        return await quotes.get_quote(source, symbol, requested_at=now(), cache=quote_cache)

    @mcp.tool
    async def search_symbol(
        query: Annotated[
            str,
            Field(
                description=(
                    "Ticker, partial ticker, or company name to look up, e.g. "
                    "OGDC, 'meezan bank', 'oil and gas' (case-insensitive)."
                )
            ),
        ],
    ) -> SymbolSearchResponse:
        """Resolve a ticker or company name to KSE-100 symbols.

        Matching is offline against a committed KSE-100 snapshot. Exact ticker
        matches rank above ticker prefixes, then company-name prefixes, then
        fuzzy/typo matches; ties break by ticker. At most 10 results are
        returned. Unknown input returns an empty ``results`` list rather than a
        guessed ticker. Every response carries the snapshot source, its capture
        timestamp, a freshness note, and the not-investment-advice disclaimer.
        """
        return search.search_symbol(query, requested_at=now())

    @mcp.tool
    async def list_sectors() -> SectorListResponse:
        """List the canonical PSX sector names.

        Returns every sector name accepted by ``get_sector_performance``,
        deterministically sorted. The taxonomy is a committed, versioned
        offline fixture, so this tool makes no network requests. The response
        carries a count, the taxonomy source and capture timestamp, a freshness
        note, and the not-investment-advice disclaimer.
        """
        return sectors.list_sectors(requested_at=now())

    @mcp.tool
    async def get_sector_performance(
        sector: Annotated[
            str,
            Field(
                description=(
                    "Canonical PSX sector name, e.g. 'COMMERCIAL BANKS' or "
                    "'FERTILIZER'. Case, whitespace, and '&'/'AND' are folded."
                )
            ),
        ],
    ) -> SectorPerformanceResponse:
        """Return a PSX sector's day performance from KSE-100 constituents.

        The response reports constituent count, advancers/decliners/unchanged,
        the index-weight-weighted average CHANGE (%), summed IDX POINT
        contribution, total volume, and the top three gainers and losers. PSX
        does not publish a per-sector index level, so index_value,
        index_change, and index_change_percent are null with a note rather than
        estimated. Unknown sectors return a typed unknown_sector error that
        points at list_sectors(); a known sector with no constituents returns
        empty_sector. Every response carries source, freshness, cache status,
        and the not-investment-advice disclaimer.
        """
        return await sectors.get_sector_performance(
            sector_client, sector, requested_at=now(), cache=quote_cache
        )

    return mcp


def main() -> None:
    create_server().run()
