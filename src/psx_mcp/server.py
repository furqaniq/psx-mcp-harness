"""FastMCP server entrypoint."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated

from fastmcp import FastMCP
from pydantic import Field

from psx_mcp.models import QuoteResponse
from psx_mcp.sources.base import QuoteSource
from psx_mcp.sources.psx_portal import PSXPortalSource
from psx_mcp.tools import quotes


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

    return mcp


def main() -> None:
    create_server().run()
