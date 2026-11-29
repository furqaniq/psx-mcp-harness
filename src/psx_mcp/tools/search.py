"""Symbol search orchestration: index lookup, envelope, snapshot provenance."""

from datetime import datetime

from psx_mcp.models import ResponseMeta, SourceRef, SymbolIndex, SymbolSearchResponse
from psx_mcp.symbols import load_index, search

SOURCE_NAME = "PSX Data Portal (KSE-100 index snapshot)"
STALE_AFTER_DAYS = 180


def search_symbol(query: str, requested_at: datetime) -> SymbolSearchResponse:
    """Resolve free text to ranked KSE-100 symbols; never to a guessed ticker."""
    index = load_index()
    results = search(query, index)
    return SymbolSearchResponse(
        ok=True,
        query=query,
        results=results,
        count=len(results),
        meta=_meta(index, requested_at),
    )


def _meta(index: SymbolIndex, requested_at: datetime) -> ResponseMeta:
    age = int((requested_at - index.captured_at).total_seconds())
    is_stale = age < 0 or age > STALE_AFTER_DAYS * 24 * 60 * 60

    note = (
        f"Symbol index snapshot {index.version} "
        f"({index.row_count} KSE-100 constituents), "
        f"captured {index.captured_at.date().isoformat()}."
    )
    if age < 0:
        note += " Snapshot timestamp is ahead of the request time; clock skew suspected."
    elif is_stale:
        note += (
            f" Snapshot is older than {STALE_AFTER_DAYS} days; refresh it with "
            "scripts/capture_kse100.py."
        )

    return ResponseMeta(
        source=SourceRef(name=SOURCE_NAME, url=index.sources.constituents),
        fetched_at=requested_at,
        data_timestamp=index.captured_at,
        data_age_seconds=age,
        is_stale=is_stale,
        freshness_note=note,
    )
