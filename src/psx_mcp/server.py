"""FastMCP server entrypoint."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated

from fastmcp import FastMCP
from pydantic import Field

from psx_mcp.cache import AsyncTTLCache
from psx_mcp.models import QuoteResponse, SectorListResponse, SymbolSearchResponse
from psx_mcp.sources.base import QuoteSource
from psx_mcp.sources.psx_portal import PSXPortalSource
from psx_mcp.tools import quotes, search, sectors


def create_server(
    quote_source: QuoteSource | None = None,
    clock: Callable[[], datetime] | None = None,
    cache: AsyncTTLCache | None = None,
) -> FastMCP:
    """Build the MCP server, optionally with an injected source, clock, and cache."""
    now = clock or (lambda: datetime.now(UTC))
    source = quote_source or PSXPortalSource()
    quote_cache = cache if cache is not None else AsyncTTLCache(clock=now)

    @asynccontextmanager
    async def lifespan(_: FastMCP) -> AsyncIterator[dict[str, object]]:
        try:
            yield {}
        finally:
            close = getattr(source, "aclose", None)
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

    return mcp


def main() -> None:
    create_server().run()
