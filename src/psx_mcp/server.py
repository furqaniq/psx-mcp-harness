"""FastMCP server entrypoint."""

import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated

from fastmcp import FastMCP
from pydantic import Field

from psx_mcp import __version__
from psx_mcp.cache import AsyncTTLCache
from psx_mcp.models import (
    CompanyFinancialsResponse,
    QuoteResponse,
    SectorListResponse,
    SectorPerformanceResponse,
    SymbolSearchResponse,
)
from psx_mcp.sources.base import FilingSource, FinancialsSource, QuoteSource, SectorSource
from psx_mcp.sources.company_financials import PSXFinancialsSource
from psx_mcp.sources.kse100 import KSE100Source
from psx_mcp.sources.pdf_filing import PSXFilingsSource
from psx_mcp.sources.psx_portal import PSXPortalSource
from psx_mcp.tools import financials, quotes, search, sectors

ENRICHMENT_ENV = "PSX_MCP_FILING_ENRICHMENT"
LOCAL_DIR_ENV = "PSX_MCP_FILING_LOCAL_DIR"


def create_server(
    quote_source: QuoteSource | None = None,
    clock: Callable[[], datetime] | None = None,
    cache: AsyncTTLCache | None = None,
    sector_source: SectorSource | None = None,
    financials_source: FinancialsSource | None = None,
    filing_source: FilingSource | None = None,
    filing_local_dir: str | None = None,
) -> FastMCP:
    """Build the MCP server, optionally with injected sources, clock, and cache.

    PDF filing enrichment is opt-in because PSX serves these documents slowly.
    It is enabled by an injected ``filing_source``, a truthy
    ``PSX_MCP_FILING_ENRICHMENT``, or a ``PSX_MCP_FILING_LOCAL_DIR`` override.
    """
    now = clock or (lambda: datetime.now(UTC))
    source = quote_source or PSXPortalSource()
    sector_client = sector_source or KSE100Source()
    financials_client = financials_source or PSXFinancialsSource()
    quote_cache = cache if cache is not None else AsyncTTLCache(clock=now)

    local_dir = filing_local_dir or os.environ.get(LOCAL_DIR_ENV) or None
    filing_client = filing_source
    if filing_client is None and (_env_truthy(ENRICHMENT_ENV) or local_dir is not None):
        filing_client = PSXFilingsSource(local_dir=local_dir)

    close_targets = (source, sector_client, financials_client, filing_client)

    @asynccontextmanager
    async def lifespan(_: FastMCP) -> AsyncIterator[dict[str, object]]:
        try:
            yield {}
        finally:
            closed: set[int] = set()
            for target in close_targets:
                if target is None or id(target) in closed:
                    continue
                closed.add(id(target))
                close = getattr(target, "aclose", None)
                if callable(close):
                    await close()

    mcp = FastMCP("psx-mcp", version=__version__, lifespan=lifespan)

    @mcp.tool
    async def get_quote(
        symbol: Annotated[
            str,
            Field(description="PSX ticker symbol, e.g. OGDC or HBL (case-insensitive)."),
        ],
    ) -> QuoteResponse:
        """Return the last-session quote for one PSX symbol.

        Use this for any question about a stock's current or last price, quote,
        or trading level; do not substitute ``search_symbol`` for a price.
        Successful responses include price, change, percent change, OHLC,
        volume, the source's data timestamp, a freshness note, cache status,
        and the not-investment-advice disclaimer. Failures return ``ok=false``
        with a machine-readable ``error.kind`` (unknown_symbol,
        source_unavailable, rate_limited, robots_denied, or parse_failure)
        instead of a fabricated quote.
        """
        return await quotes.get_quote(source, symbol, requested_at=now(), cache=quote_cache)

    @mcp.tool
    async def get_company_financials(
        symbol: Annotated[
            str,
            Field(description="PSX ticker symbol, e.g. OGDC or HBL (case-insensitive)."),
        ],
    ) -> CompanyFinancialsResponse:
        """Return published and explicitly derived company financials.

        The response reports EPS TTM (derived only when the latest annual and
        quarterly EPS rows allow it, with its calculation in eps_ttm_basis),
        the latest quarter and annual EPS with period labels, the published P/E
        (TTM), market cap in PKR, shares outstanding, sector, source, data
        timestamp, cache status, and the not-investment-advice disclaimer.

        Dividend yield, last dividend, and book value per share are null with a
        reason in ``missing_fields`` because the PSX company page does not
        publish structured values for them; they are never guessed. Unknown
        symbols return a typed unknown_symbol error, page drift a parse_failure,
        and source outages a source_unavailable error.

        When PDF filing enrichment is enabled, an optional ``filing`` block
        reports the filing's status and which null fields it filled. A corrupt
        or unavailable filing is reported there while the structured response
        still succeeds; a bad filing never fails the tool.
        """
        return await financials.get_company_financials(
            financials_client,
            symbol,
            requested_at=now(),
            cache=quote_cache,
            filing_source=filing_client,
            filing_cache=quote_cache,
        )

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

        Use this only to resolve a company name or partial ticker to a ticker;
        for a price or quote, call ``get_quote`` with the resolved symbol.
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

        Use this when the user asks what sectors exist or wants the list, not to
        answer a sector-performance question. Returns every sector name accepted
        by ``get_sector_performance``, deterministically sorted. The taxonomy is
        a committed, versioned offline fixture, so this tool makes no network
        requests. The response carries a count, the taxonomy source and capture
        timestamp, a freshness note, and the not-investment-advice disclaimer.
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

        Use this for any question about how a named sector performed. Pass the
        user's sector phrase directly: the tool folds case, whitespace, and
        ``&``/``AND`` and returns a typed ``unknown_sector`` error if the name is
        invalid, so there is no need to call ``list_sectors`` first.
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


def _env_truthy(name: str) -> bool:
    raw = os.environ.get(name)
    return raw is not None and raw.strip().lower() in {"1", "true", "yes"}


def main() -> None:
    create_server().run()
