"""Quote tool orchestration: cache, source call, envelope, freshness metadata."""

from datetime import UTC, datetime

from psx_mcp.cache import AsyncTTLCache
from psx_mcp.errors import ErrorKind, QuoteSourceError, ToolError
from psx_mcp.models import (
    CacheInfo,
    CacheStatus,
    Disclaimer,
    Quote,
    QuoteResponse,
    ResponseMeta,
    SourceRef,
)
from psx_mcp.sources.base import QuoteSource

STALE_AFTER_SECONDS = 15 * 60
_STALE_SERVE_KINDS = frozenset(
    {ErrorKind.SOURCE_UNAVAILABLE, ErrorKind.RATE_LIMITED, ErrorKind.ROBOTS_DENIED}
)


async def get_quote(
    source: QuoteSource,
    symbol: str,
    requested_at: datetime | None = None,
    cache: AsyncTTLCache | None = None,
) -> QuoteResponse:
    """Return a quote envelope or a typed error; never a defaulted quote."""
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
            quote = await source.get_quote(normalized)
        else:
            result = await cache.fetch(
                f"quote:{normalized}",
                cache.config.quote_ttl,
                lambda: source.get_quote(normalized),
                serve_stale_on=_is_source_outage,
            )
            quote = result.value
            cache_info = result.info()
    except QuoteSourceError as exc:
        return _error_response(source.source_ref(normalized), exc.kind, str(exc), requested_at)

    return QuoteResponse(
        ok=True,
        quote=quote,
        meta=_meta_for(source.source_ref(normalized), quote, requested_at, cache_info),
    )


def _is_source_outage(exc: Exception) -> bool:
    return isinstance(exc, QuoteSourceError) and exc.kind in _STALE_SERVE_KINDS


def _error_response(
    source_ref: SourceRef,
    kind: ErrorKind,
    message: str,
    requested_at: datetime,
) -> QuoteResponse:
    return QuoteResponse(
        ok=False,
        error=ToolError(kind=kind, message=message),
        meta=ResponseMeta(source=source_ref, fetched_at=requested_at),
    )


def _meta_for(
    source_ref: SourceRef,
    quote: Quote,
    requested_at: datetime,
    cache_info: CacheInfo | None,
) -> ResponseMeta:
    age = int((requested_at - quote.data_timestamp).total_seconds())
    is_stale, note = _freshness(age)
    if cache_info is not None and cache_info.status is CacheStatus.STALE:
        is_stale = True
        note += " Stale-served from cache during a source outage; cached data may be out of date."
    return ResponseMeta(
        source=source_ref,
        fetched_at=requested_at,
        data_timestamp=quote.data_timestamp,
        data_age_seconds=age,
        is_stale=is_stale,
        freshness_note=note,
        cache=cache_info,
        disclaimer=Disclaimer(),
    )


def _freshness(age_seconds: int) -> tuple[bool, str]:
    if age_seconds < 0:
        return True, "Data timestamp is ahead of the request time; clock skew suspected."
    if age_seconds <= STALE_AFTER_SECONDS:
        return False, "Data is current, though it may be delayed by up to 15 minutes."
    if age_seconds < 24 * 60 * 60:
        return True, (
            f"Data is {_humanize_age(age_seconds)} old; the market may be closed "
            "or the source may be delayed."
        )
    days = age_seconds // (24 * 60 * 60)
    return True, (
        f"Data is more than {days} day{'s' if days != 1 else ''} old; the market is "
        "likely closed or the source is stale."
    )


def _humanize_age(age_seconds: int) -> str:
    hours, remainder = divmod(age_seconds, 60 * 60)
    minutes = remainder // 60
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"
