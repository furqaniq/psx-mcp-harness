from datetime import UTC, datetime, timedelta
from typing import Any

from fastmcp import Client

from psx_mcp.server import create_server
from psx_mcp.symbols import load_index
from psx_mcp.tools.search import STALE_AFTER_DAYS

INDEX = load_index()
REQUESTED_AT = INDEX.captured_at + timedelta(days=2)


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


async def call_search(query: str, requested_at: datetime = REQUESTED_AT) -> dict[str, Any]:
    async with Client(create_server(clock=lambda: requested_at)) as client:
        result = await client.call_tool("search_symbol", {"query": query})
    assert result.structured_content is not None
    return result.structured_content


async def test_fuzzy_query_returns_ranked_match_with_metadata() -> None:
    payload = await call_search("mezan bank")

    assert payload["ok"] is True
    assert payload["query"] == "mezan bank"
    assert payload["count"] == 1
    assert payload["results"] == [
        {
            "symbol": "MEBL",
            "name": "Meezan Bank Limited",
            "sector": "COMMERCIAL BANKS",
            "match_type": "fuzzy",
            "score": 0.9524,
        }
    ]
    assert payload["error"] is None

    meta = payload["meta"]
    assert meta["source"] == {
        "name": "PSX Data Portal (KSE-100 index snapshot)",
        "url": "https://dps.psx.com.pk/indices/KSE100",
    }
    assert meta["fetched_at"] == _iso(REQUESTED_AT)
    assert meta["data_timestamp"] == _iso(INDEX.captured_at)
    assert meta["data_age_seconds"] == 2 * 24 * 60 * 60
    assert meta["is_stale"] is False
    assert "snapshot" in meta["freshness_note"]
    assert meta["disclaimer"]["not_investment_advice"] is True
    assert meta["disclaimer"]["data_may_be_delayed"] is True


async def test_unknown_query_returns_empty_typed_result() -> None:
    payload = await call_search("zzzzqqq")

    assert payload["ok"] is True
    assert payload["results"] == []
    assert payload["count"] == 0
    assert payload["error"] is None
    assert payload["meta"]["disclaimer"]["not_investment_advice"] is True


async def test_blank_query_returns_empty_result_without_error() -> None:
    payload = await call_search("   ")

    assert payload["ok"] is True
    assert payload["results"] == []
    assert payload["count"] == 0
    assert payload["error"] is None


async def test_output_uses_domain_fields_not_index_markup() -> None:
    payload = await call_search("OGDC")

    assert set(payload) == {"ok", "query", "results", "count", "error", "meta"}
    assert set(payload["results"][0]) == {"symbol", "name", "sector", "match_type", "score"}
    serialized = str(payload)
    for markup in ("tbl__symbol", "data-order", "<td"):
        assert markup not in serialized


async def test_old_snapshot_is_flagged_stale() -> None:
    requested_at = INDEX.captured_at + timedelta(days=STALE_AFTER_DAYS + 1)

    payload = await call_search("OGDC", requested_at=requested_at)

    assert payload["meta"]["is_stale"] is True
    assert "refresh" in payload["meta"]["freshness_note"]
