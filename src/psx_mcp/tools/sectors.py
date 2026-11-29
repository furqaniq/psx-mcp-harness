"""Sector tools: canonical taxonomy, KSE-100 derived performance, metadata."""

from datetime import UTC, datetime
from typing import Literal

from psx_mcp.cache import AsyncTTLCache
from psx_mcp.errors import ErrorKind, QuoteSourceError, ToolError
from psx_mcp.models import (
    CacheInfo,
    CacheStatus,
    Disclaimer,
    KSE100Constituent,
    KSE100Snapshot,
    ResponseMeta,
    SectorListResponse,
    SectorMover,
    SectorPerformance,
    SectorPerformanceResponse,
    SectorTaxonomy,
    SourceRef,
    SymbolIndex,
)
from psx_mcp.sectors import canonical_sector, load_taxonomy
from psx_mcp.sources.base import SectorSource
from psx_mcp.symbols import load_index

SOURCE_NAME = "PSX Data Portal (company pages, KSE-100 snapshot)"
STALE_AFTER_DAYS = 180
STALE_AFTER_SECONDS = 15 * 60
CACHE_KEY = "sector-performance:kse100"
TOP_MOVERS = 3
INDEX_LEVEL_NOTE = (
    "PSX does not publish a per-sector index level. index_value, index_change, "
    "and index_change_percent are null rather than estimated from constituent weights."
)
_STALE_SERVE_KINDS = frozenset(
    {ErrorKind.SOURCE_UNAVAILABLE, ErrorKind.RATE_LIMITED, ErrorKind.ROBOTS_DENIED}
)


def list_sectors(requested_at: datetime) -> SectorListResponse:
    """Return the canonical sector names, sorted, with provenance metadata."""
    taxonomy = load_taxonomy()
    sectors = sorted(taxonomy.sectors)
    return SectorListResponse(
        ok=True,
        sectors=sectors,
        count=len(sectors),
        meta=_taxonomy_meta(taxonomy, requested_at),
    )


async def get_sector_performance(
    source: SectorSource,
    sector: str,
    requested_at: datetime | None = None,
    cache: AsyncTTLCache | None = None,
) -> SectorPerformanceResponse:
    """Derive a sector's day performance from the KSE-100 constituent table.

    The shared constituents table is cached under the quote TTL: its rows carry
    last-session prices and daily moves, so the longer fundamentals TTL would
    serve yesterday's performance. A stale cached table may answer a source
    outage, marked as stale in ``meta``.
    """
    requested_at = requested_at or datetime.now(UTC)
    canonical = canonical_sector(sector)
    if canonical is None:
        return _error_response(
            source.source_ref(),
            ErrorKind.UNKNOWN_SECTOR,
            (
                f"Unknown PSX sector {sector!r}. Call list_sectors() to see the "
                f"{load_taxonomy().sector_count} valid sector names."
            ),
            requested_at,
        )

    cache_info: CacheInfo | None = None
    try:
        if cache is None:
            snapshot = await source.get_kse100_snapshot()
        else:
            result = await cache.fetch(
                CACHE_KEY,
                cache.config.quote_ttl,
                source.get_kse100_snapshot,
                serve_stale_on=_is_source_outage,
            )
            snapshot = result.value
            cache_info = result.info()
    except QuoteSourceError as exc:
        return _error_response(source.source_ref(), exc.kind, str(exc), requested_at)

    performance = compute_sector_performance(canonical, snapshot, load_index())
    if performance is None:
        return _error_response(
            source.source_ref(),
            ErrorKind.EMPTY_SECTOR,
            (
                f"Sector {canonical!r} has no KSE-100 constituents in the current "
                "snapshot; the sector taxonomy and symbol dataset may have drifted."
            ),
            requested_at,
        )

    return SectorPerformanceResponse(
        ok=True,
        performance=performance,
        meta=_sector_meta(source.source_ref(), snapshot, requested_at, cache_info),
    )


def compute_sector_performance(
    sector: str,
    snapshot: KSE100Snapshot,
    index: SymbolIndex | None = None,
) -> SectorPerformance | None:
    """Aggregate the KSE-100 rows mapped to ``sector``, or return ``None``.

    Advancers/decliners/unchanged use the sign of the raw absolute ``CHANGE``
    so a move rounded to ``0.00%`` is not silently called flat. Gainers sort by
    ``CHANGE (%)`` descending, losers ascending, with ticker ascending as the
    deterministic tie-break. Percentages and point contributions are rounded to
    two decimals; counts and volume are exact.
    """
    symbol_index = index if index is not None else load_index()
    sector_by_symbol = {entry.symbol: entry.sector for entry in symbol_index.symbols}
    rows = [row for row in snapshot.constituents if sector_by_symbol.get(row.symbol) == sector]
    if not rows:
        return None

    advancers = sum(1 for row in rows if row.change > 0)
    decliners = sum(1 for row in rows if row.change < 0)
    unchanged = len(rows) - advancers - decliners

    weight_sum = sum(row.index_weight_percent for row in rows)
    weighted: float
    weighting_method: Literal["index_weight", "simple_average"]
    if weight_sum > 0:
        weighted = sum(row.index_weight_percent * row.change_percent for row in rows) / weight_sum
        weighting_method = "index_weight"
        calculation_note = (
            "Weighted by each constituent's IDX WTG (%); weights are rounded by "
            "the source page to two decimals."
        )
    else:
        weighted = sum(row.change_percent for row in rows) / len(rows)
        weighting_method = "simple_average"
        calculation_note = (
            "Constituent index weights sum to zero, so the sector change is a "
            "simple average of constituent CHANGE (%) values."
        )
    calculation_note += (
        " Percentages and index points are rounded to 2 decimals; counts and volume are exact."
    )

    gainers = sorted(
        (row for row in rows if row.change > 0),
        key=lambda row: (-row.change_percent, row.symbol),
    )
    losers = sorted(
        (row for row in rows if row.change < 0),
        key=lambda row: (row.change_percent, row.symbol),
    )

    return SectorPerformance(
        sector=sector,
        constituent_count=len(rows),
        advancers=advancers,
        decliners=decliners,
        unchanged=unchanged,
        weighted_change_percent=_round2(weighted),
        weighting_method=weighting_method,
        contribution_points=_round2(sum(row.index_points for row in rows)),
        total_volume=sum(row.volume for row in rows),
        index_level_note=INDEX_LEVEL_NOTE,
        calculation_note=calculation_note,
        top_gainers=[_mover(row) for row in gainers[:TOP_MOVERS]],
        top_losers=[_mover(row) for row in losers[:TOP_MOVERS]],
    )


def _mover(row: KSE100Constituent) -> SectorMover:
    return SectorMover(
        symbol=row.symbol,
        name=row.name,
        price=_round2(row.price),
        change=_round2(row.change),
        change_percent=_round2(row.change_percent),
    )


def _round2(value: float) -> float:
    return round(value, 2) + 0.0


def _taxonomy_meta(taxonomy: SectorTaxonomy, requested_at: datetime) -> ResponseMeta:
    age = int((requested_at - taxonomy.captured_at).total_seconds())
    is_stale = age < 0 or age > STALE_AFTER_DAYS * 24 * 60 * 60

    note = (
        f"Canonical PSX sector taxonomy {taxonomy.version} "
        f"({taxonomy.sector_count} sectors), captured "
        f"{taxonomy.captured_at.date().isoformat()} from company-page sector labels."
    )
    if age < 0:
        note += " Taxonomy timestamp is ahead of the request time; clock skew suspected."
    elif is_stale:
        note += (
            f" Taxonomy is older than {STALE_AFTER_DAYS} days; refresh it alongside "
            "the KSE-100 snapshot."
        )

    return ResponseMeta(
        source=SourceRef(name=SOURCE_NAME, url=taxonomy.sources.sectors),
        fetched_at=requested_at,
        data_timestamp=taxonomy.captured_at,
        data_age_seconds=age,
        is_stale=is_stale,
        freshness_note=note,
    )


def _sector_meta(
    source_ref: SourceRef,
    snapshot: KSE100Snapshot,
    requested_at: datetime,
    cache_info: CacheInfo | None,
) -> ResponseMeta:
    timestamp = snapshot.page_timestamp
    if timestamp is None:
        age = None
        is_stale = None
        note = (
            "The PSX KSE-100 constituents page did not publish a data timestamp; "
            "freshness could not be verified. Values reflect the last trading session."
        )
    else:
        age = int((requested_at - timestamp).total_seconds())
        is_stale, note = _freshness(age)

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


def _freshness(age_seconds: int) -> tuple[bool, str]:
    if age_seconds < 0:
        return True, "Data timestamp is ahead of the request time; clock skew suspected."
    if age_seconds <= STALE_AFTER_SECONDS:
        return False, "Data is current, though it may be delayed by up to 15 minutes."
    if age_seconds < 24 * 60 * 60:
        hours, remainder = divmod(age_seconds, 60 * 60)
        minutes = remainder // 60
        age = f"{hours}h {minutes}m" if hours else f"{minutes}m"
        return True, (f"Data is {age} old; the market may be closed or the source may be delayed.")
    days = age_seconds // (24 * 60 * 60)
    return True, (
        f"Data is more than {days} day{'s' if days != 1 else ''} old; the market is "
        "likely closed or the source is stale."
    )


def _is_source_outage(exc: Exception) -> bool:
    return isinstance(exc, QuoteSourceError) and exc.kind in _STALE_SERVE_KINDS


def _error_response(
    source_ref: SourceRef,
    kind: ErrorKind,
    message: str,
    requested_at: datetime,
) -> SectorPerformanceResponse:
    return SectorPerformanceResponse(
        ok=False,
        error=ToolError(kind=kind, message=message),
        meta=ResponseMeta(source=source_ref, fetched_at=requested_at),
    )
