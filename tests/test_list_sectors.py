from datetime import UTC, datetime, timedelta
from typing import Any

import respx
from fastmcp import Client

from psx_mcp.sectors import load_taxonomy
from psx_mcp.server import create_server
from psx_mcp.tools.sectors import STALE_AFTER_DAYS

TAXONOMY = load_taxonomy()
REQUESTED_AT = TAXONOMY.captured_at + timedelta(days=2)


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


async def call_list_sectors(requested_at: datetime = REQUESTED_AT) -> dict[str, Any]:
    async with Client(create_server(clock=lambda: requested_at)) as client:
        result = await client.call_tool("list_sectors", {})
    assert result.structured_content is not None
    return result.structured_content


async def test_list_sectors_matches_the_fixture_exactly() -> None:
    payload = await call_list_sectors()

    assert payload["ok"] is True
    assert payload["sectors"] == TAXONOMY.sectors
    assert payload["count"] == TAXONOMY.sector_count
    assert payload["error"] is None
    assert payload["sectors"] == sorted(payload["sectors"])


async def test_list_sectors_is_deterministic() -> None:
    first = await call_list_sectors()
    second = await call_list_sectors()

    assert first == second


async def test_list_sectors_carries_source_timestamp_and_disclaimer() -> None:
    payload = await call_list_sectors()

    meta = payload["meta"]
    assert meta["source"] == {
        "name": "PSX Data Portal (company pages, KSE-100 snapshot)",
        "url": TAXONOMY.sources.sectors,
    }
    assert meta["fetched_at"] == _iso(REQUESTED_AT)
    assert meta["data_timestamp"] == _iso(TAXONOMY.captured_at)
    assert meta["data_age_seconds"] == 2 * 24 * 60 * 60
    assert meta["is_stale"] is False
    assert "taxonomy" in meta["freshness_note"]
    assert meta["disclaimer"]["not_investment_advice"] is True
    assert meta["disclaimer"]["data_may_be_delayed"] is True


async def test_old_taxonomy_is_flagged_stale() -> None:
    requested_at = TAXONOMY.captured_at + timedelta(days=STALE_AFTER_DAYS + 1)

    payload = await call_list_sectors(requested_at)

    assert payload["meta"]["is_stale"] is True
    assert "refresh" in payload["meta"]["freshness_note"]


async def test_list_sectors_makes_no_network_calls() -> None:
    with respx.mock(assert_all_called=False) as router:
        payload = await call_list_sectors()

    assert router.calls == []
    assert payload["ok"] is True
    assert payload["count"] > 0
