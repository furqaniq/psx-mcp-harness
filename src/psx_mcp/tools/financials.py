"""Company financials tool orchestration: cache, source call, metadata."""

from datetime import UTC, datetime

from psx_mcp.cache import AsyncTTLCache
from psx_mcp.errors import ErrorKind, QuoteSourceError, ToolError
from psx_mcp.models import (
    CacheInfo,
    CacheStatus,
    CompanyFinancials,
    CompanyFinancialsResponse,
    Disclaimer,
    ResponseMeta,
    SourceRef,
)
from psx_mcp.sources.base import FinancialsSource

_STALE_SERVE_KINDS = frozenset(
    {ErrorKind.SOURCE_UNAVAILABLE, ErrorKind.RATE_LIMITED, ErrorKind.ROBOTS_DENIED}
)


async def get_company_financials(
    source: FinancialsSource,
    symbol: str,
    requested_at: datetime | None = None,
    cache: AsyncTTLCache | None = None,
) -> CompanyFinancialsResponse:
    """Return company financials or a typed error; never a defaulted figure.

    Financials use the shared cache's fundamentals TTL (24h by default), which
    matches how often company statements change. A cached value may answer a
    source outage and is marked stale in ``meta``.
    """
    requested_at = requested_at or datetime.now(UTC)
    normalized = symbol.strip().upper()
    if not normalized:
        return _error_response(
            source.source_ref(normalized),
            ErrorKind.UNKNOWN_SYMBOL,
            "A non-empty ticker symbol is required.",
            requested_at,
        )

    cache_info: CacheInfo | None = None
    try:
        if cache is None:
            financials = await source.get_financials(normalized)
        else:
            result = await cache.fetch(
                f"financials:{normalized}",
                cache.config.fundamentals_ttl,
                lambda: source.get_financials(normalized),
                serve_stale_on=_is_source_outage,
            )
            financials = result.value
            cache_info = result.info()
    except QuoteSourceError as exc:
        return _error_response(source.source_ref(normalized), exc.kind, str(exc), requested_at)

    return CompanyFinancialsResponse(
        ok=True,
        financials=financials,
        meta=_meta_for(source.source_ref(normalized), financials, requested_at, cache_info),
    )


def _is_source_outage(exc: Exception) -> bool:
    return isinstance(exc, QuoteSourceError) and exc.kind in _STALE_SERVE_KINDS


def _error_response(
    source_ref: SourceRef,
    kind: ErrorKind,
    message: str,
    requested_at: datetime,
) -> CompanyFinancialsResponse:
    return CompanyFinancialsResponse(
        ok=False,
        error=ToolError(kind=kind, message=message),
        meta=ResponseMeta(source=source_ref, fetched_at=requested_at),
    )


def _meta_for(
    source_ref: SourceRef,
    financials: CompanyFinancials,
    requested_at: datetime,
    cache_info: CacheInfo | None,
) -> ResponseMeta:
    timestamp = financials.data_timestamp
    if timestamp is None:
        age = None
        is_stale = None
        note = (
            "The company page did not publish an as-of timestamp; financial periods "
            "are shown as published."
        )
    else:
        age = int((requested_at - timestamp).total_seconds())
        is_stale = None
        note = (
            "Financials are cached for up to 24 hours. The page's as-of timestamp "
            "refers to its market-data block, not to the fiscal period end."
        )
        if age < 0:
            note += " The timestamp is ahead of the request time; clock skew suspected."

    if cache_info is not None and cache_info.status is CacheStatus.STALE:
        is_stale = True
        note += " Stale-served from cache during a source outage; cached data may be out of date."

    return ResponseMeta(
        source=source_ref,
        fetched_at=requested_at,
        data_timestamp=timestamp,
        data_age_seconds=age,
        is_stale=is_stale,
        freshness_note=note,
        cache=cache_info,
        disclaimer=Disclaimer(),
    )
