"""FastMCP server entrypoint."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated

from fastmcp import FastMCP
from pydantic import Field

from psx_mcp.models import QuoteResponse, SymbolSearchResponse
from psx_mcp.sources.base import QuoteSource
from psx_mcp.sources.psx_portal import PSXPortalSource
from psx_mcp.tools import quotes, search


def create_server(
    quote_source: QuoteSource | None = None,
    clock: Callable[[], datetime] | None = None,
) -> FastMCP:
    """Build the MCP server, optionally with an injected source and clock."""
    mcp = FastMCP("psx-mcp")
    source = quote_source or PSXPortalSource()
    now = clock or (lambda: datetime.now(UTC))

    @mcp.tool
    async def get_quote(
        symbol: Annotated[
            str,
            Field(description="PSX ticker symbol, e.g. OGDC or HBL (case-insensitive)."),
        ],
    ) -> QuoteResponse:
        """Return the last-session quote for one PSX symbol.

        Successful responses include price, change, percent change, OHLC,
        volume, the source's data timestamp, a freshness note, and the
        not-investment-advice disclaimer. Failures return ``ok=false`` with a
        machine-readable ``error.kind`` (unknown_symbol, source_unavailable, or
        parse_failure) instead of a fabricated quote.
        """
        return await quotes.get_quote(source, symbol, requested_at=now())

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

    return mcp


def main() -> None:
    create_server().run()
