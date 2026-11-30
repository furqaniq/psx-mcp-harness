"""Company financials tool orchestration: cache, source call, metadata.

An optional PDF filing source can enrich the structured company-page
financials. The page is primary: a filing only fills fields the page leaves
null, and any disagreement is reported as a note rather than overwriting the
page value. Filing enrichment never fails the tool: a corrupt or unavailable
filing is reported inside ``financials.filing`` while the structured response
still succeeds.
"""

from datetime import UTC, datetime
from typing import Any

from psx_mcp.cache import AsyncTTLCache
from psx_mcp.errors import ErrorKind, QuoteSourceError, ToolError
from psx_mcp.models import (
    CacheInfo,
    CacheStatus,
    CompanyFinancials,
    CompanyFinancialsResponse,
    Disclaimer,
    FilingFinancials,
    FilingInfo,
    FilingStatus,
    ResponseMeta,
    SourceRef,
)
from psx_mcp.sources.base import FilingSource, FinancialsSource

_STALE_SERVE_KINDS = frozenset(
    {ErrorKind.SOURCE_UNAVAILABLE, ErrorKind.RATE_LIMITED, ErrorKind.ROBOTS_DENIED}
)
_FILING_FAILURE_STATUS = {
    ErrorKind.SOURCE_UNAVAILABLE: FilingStatus.SOURCE_UNAVAILABLE,
    ErrorKind.RATE_LIMITED: FilingStatus.SOURCE_UNAVAILABLE,
    ErrorKind.ROBOTS_DENIED: FilingStatus.SOURCE_UNAVAILABLE,
    ErrorKind.PARSE_FAILURE: FilingStatus.PARSE_FAILURE,
}


class _NotIndexed(Exception):
    """Internal signal so the cache does not store a registry miss."""


async def get_company_financials(
    source: FinancialsSource,
    symbol: str,
    requested_at: datetime | None = None,
    cache: AsyncTTLCache | None = None,
    filing_source: FilingSource | None = None,
    filing_cache: AsyncTTLCache | None = None,
) -> CompanyFinancialsResponse:
    """Return company financials or a typed error; never a defaulted figure.

    Financials use the shared cache's fundamentals TTL (24h by default), which
    matches how often company statements change. A cached value may answer a
    source outage and is marked stale in ``meta``.

    When ``filing_source`` is set, a PDF filing may fill fields the company
    page leaves null. A filing failure is reported in ``financials.filing``
    with ``ok=true``; the structured financials are still returned.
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

    if filing_source is not None:
        financials = await _enrich_with_filing(financials, normalized, filing_source, filing_cache)

    return CompanyFinancialsResponse(
        ok=True,
        financials=financials,
        meta=_meta_for(source.source_ref(normalized), financials, requested_at, cache_info),
    )


async def _enrich_with_filing(
    financials: CompanyFinancials,
    symbol: str,
    filing_source: FilingSource,
    filing_cache: AsyncTTLCache | None,
) -> CompanyFinancials:
    """Attach filing enrichment, converting any filing failure to status data."""
    try:
        filing = await _load_filing(filing_source, symbol, filing_cache)
    except QuoteSourceError as exc:
        info = FilingInfo(
            source=filing_source.source_ref(symbol),
            status=_FILING_FAILURE_STATUS.get(exc.kind, FilingStatus.PARSE_FAILURE),
            error=ToolError(kind=exc.kind, message=str(exc)),
            notes=[
                "Filing enrichment failed; the structured financials are returned "
                "unchanged. A bad filing never fails the tool."
            ],
        )
        return financials.model_copy(update={"filing": info})

    if filing is None:
        info = FilingInfo(
            source=filing_source.source_ref(symbol),
            status=FilingStatus.NOT_INDEXED,
            notes=[
                f"No filing is registered for {symbol}; only the structured company page was used."
            ],
        )
        return financials.model_copy(update={"filing": info})

    merged, _ = merge_filing_financials(financials, filing)
    return merged


async def _load_filing(
    source: FilingSource,
    symbol: str,
    cache: AsyncTTLCache | None,
) -> FilingFinancials | None:
    async def load() -> FilingFinancials:
        filing = await source.get_filing_financials(symbol)
        if filing is None:
            raise _NotIndexed
        return filing

    if cache is None:
        try:
            return await load()
        except _NotIndexed:
            return None

    try:
        result = await cache.fetch(
            f"filing:{symbol}",
            cache.config.fundamentals_ttl,
            load,
        )
    except _NotIndexed:
        return None
    return result.value


def merge_filing_financials(
    financials: CompanyFinancials,
    filing: FilingFinancials,
) -> tuple[CompanyFinancials, FilingInfo]:
    """Merge filing values into structured financials without overwriting.

    The company page is primary. Only null page fields are filled, and every
    non-null disagreement becomes a cross-check note on the returned
    :class:`~psx_mcp.models.FilingInfo`. The input model is not mutated.
    """
    updates: dict[str, Any] = {}
    fields_used: list[str] = []
    notes: list[str] = [filing.pe_inputs_note, *filing.notes]

    def fill(field: str, value: Any) -> bool:
        if getattr(financials, field) is None and value is not None:
            updates[field] = value
            fields_used.append(field)
            return True
        return False

    if fill("last_dividend", filing.dividend_per_share):
        notes.append(
            "last_dividend came from the filing's declared cash dividend, not from "
            "the company page."
        )
    if fill("book_value_per_share", filing.book_value_per_share) and (
        filing.book_value_note is not None
    ):
        notes.append(filing.book_value_note)
    if fill("shares_outstanding", filing.shares_outstanding):
        notes.append("shares_outstanding came from the filing's average-shares line.")
    if fill("market_cap", filing.market_cap):
        updates["market_cap_note"] = filing.market_cap_note
        if filing.market_cap_note is not None:
            notes.append(filing.market_cap_note)
    if (
        fill("eps_latest_quarter", filing.eps_current_quarter)
        and financials.eps_latest_quarter_label is None
    ):
        updates["eps_latest_quarter_label"] = filing.period_label
        fields_used.append("eps_latest_quarter_label")

    _maybe_fill_eps_ttm(financials, filing, updates, fields_used)

    filled = set(fields_used)
    updates["missing_fields"] = [
        entry for entry in financials.missing_fields if entry.field not in filled
    ]
    notes.extend(_cross_check_notes(financials, filing))

    info = FilingInfo(
        source=filing.source,
        status=FilingStatus.PARSED,
        period_label=filing.period_label,
        period_end=filing.period_end,
        fields_used=fields_used,
        notes=notes,
    )
    updates["filing"] = info
    return financials.model_copy(update=updates), info


def _maybe_fill_eps_ttm(
    financials: CompanyFinancials,
    filing: FilingFinancials,
    updates: dict[str, Any],
    fields_used: list[str],
) -> None:
    """Roll annual EPS forward only for a Q1 filing with both quarter values."""
    if financials.eps_ttm is not None or not filing.period_label.startswith("Q1 "):
        return

    annual = filing.eps_annual
    fiscal_year_text = filing.period_label.split()[1]
    if annual is None:
        try:
            fiscal_year = int(fiscal_year_text)
        except ValueError:
            return
        if financials.eps_latest_annual_fiscal_year == fiscal_year - 1:
            annual = financials.eps_latest_annual
    if annual is None:
        return

    ttm = round(annual - filing.eps_year_ago_quarter + filing.eps_current_quarter, 2) + 0.0
    updates["eps_ttm"] = ttm
    updates["eps_ttm_basis"] = (
        f"Derived as FY{fiscal_year_text} annual EPS {annual:g} "
        f"- {filing.period_label} year-ago quarter EPS {filing.eps_year_ago_quarter:g} "
        f"+ current quarter EPS {filing.eps_current_quarter:g} = {ttm:g} (trailing "
        "twelve months). This is a derived TTM estimate, not a PSX-published TTM EPS."
    )
    fields_used.append("eps_ttm")


def _cross_check_notes(
    financials: CompanyFinancials,
    filing: FilingFinancials,
) -> list[str]:
    notes: list[str] = []
    if (
        financials.market_cap is not None
        and filing.market_cap is not None
        and financials.market_cap != filing.market_cap
    ):
        notes.append(
            "Cross-check (not overwritten): the company page reports market cap "
            f"Rs {financials.market_cap:,.0f}; the filing reports Rs {filing.market_cap:,.0f} "
            f"at {filing.period_end.isoformat()} (prose, rounded to billions). "
            "The page value is kept."
        )
    if (
        financials.shares_outstanding is not None
        and filing.shares_outstanding is not None
        and financials.shares_outstanding != filing.shares_outstanding
    ):
        notes.append(
            "Cross-check (not overwritten): the company page reports "
            f"{financials.shares_outstanding:,} shares; the filing reports "
            f"{filing.shares_outstanding:,} average shares outstanding. "
            "The page value is kept."
        )
    if (
        financials.eps_latest_quarter is not None
        and abs(financials.eps_latest_quarter - filing.eps_current_quarter) > 0.005
    ):
        notes.append(
            "Cross-check (not overwritten): the company page reports latest-quarter EPS "
            f"{financials.eps_latest_quarter:.2f}; the filing reports "
            f"{filing.eps_current_quarter:.2f}. The page value is kept."
        )
    if (
        financials.last_dividend is not None
        and filing.dividend_per_share is not None
        and abs(financials.last_dividend - filing.dividend_per_share) > 0.005
    ):
        notes.append(
            "Cross-check (not overwritten): the company page reports last dividend "
            f"{financials.last_dividend:.2f}; the filing declares "
            f"{filing.dividend_per_share:.2f}. The page value is kept."
        )
    if (
        financials.book_value_per_share is not None
        and filing.book_value_per_share is not None
        and abs(financials.book_value_per_share - filing.book_value_per_share) > 0.005
    ):
        notes.append(
            "Cross-check (not overwritten): the company page reports book value "
            f"{financials.book_value_per_share:.2f}; the filing-derived value is "
            f"{filing.book_value_per_share:.2f}. The page value is kept."
        )
    return notes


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
