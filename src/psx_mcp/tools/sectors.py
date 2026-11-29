"""Sector taxonomy tool orchestration: fixture lookup and provenance envelope."""

from datetime import datetime

from psx_mcp.models import ResponseMeta, SectorListResponse, SectorTaxonomy, SourceRef
from psx_mcp.sectors import load_taxonomy

SOURCE_NAME = "PSX Data Portal (company pages, KSE-100 snapshot)"
STALE_AFTER_DAYS = 180


def list_sectors(requested_at: datetime) -> SectorListResponse:
    """Return the canonical sector names, sorted, with provenance metadata."""
    taxonomy = load_taxonomy()
    sectors = sorted(taxonomy.sectors)
    return SectorListResponse(
        ok=True,
        sectors=sectors,
        count=len(sectors),
        meta=_meta(taxonomy, requested_at),
    )


def _meta(taxonomy: SectorTaxonomy, requested_at: datetime) -> ResponseMeta:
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
