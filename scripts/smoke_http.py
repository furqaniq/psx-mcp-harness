#!/usr/bin/env python3
"""Smoke-test a Streamable HTTP MCP endpoint.

Usage:
    uv run python scripts/smoke_http.py http://127.0.0.1:8765
    uv run python scripts/smoke_http.py https://<service>.onrender.com/mcp

The script checks the health endpoint, connects over Streamable HTTP, compares
the live tool names, descriptions, and input schemas with the in-memory stdio
registry, and calls the two offline tools. It never calls a quote, sector, or
financials tool that would reach PSX.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Sequence
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from psx_mcp import __version__
from psx_mcp.server import create_server

SERVER_NAME = "psx-mcp"
REQUIRED_TOOLS = {
    "get_company_financials",
    "get_quote",
    "get_sector_performance",
    "list_sectors",
    "search_symbol",
}
HEALTH_TIMEOUT_SECONDS = 90.0


def derive_urls(raw_url: str) -> tuple[str, str, str]:
    """Return ``(base, health, mcp)`` from a base URL or an ``/mcp`` URL."""
    parsed = urlsplit(raw_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"expected an http(s) URL, got {raw_url!r}")

    path = parsed.path.rstrip("/")
    if path.endswith("/mcp"):
        path = path[: -len("/mcp")]
    if path == "/":
        path = ""

    base = urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))
    return base, f"{base}/health", f"{base}/mcp"


def _payload(result: Any) -> dict[str, Any]:
    structured = result.structured_content
    if not isinstance(structured, dict):
        raise AssertionError("tool response has no structured content")
    return structured


def _signature(tool: Any) -> dict[str, Any]:
    return {
        "description": tool.description,
        "input_schema": tool.input_schema,
    }


def check_health(health_url: str) -> dict[str, Any]:
    response = httpx.get(health_url, timeout=HEALTH_TIMEOUT_SECONDS)
    response.raise_for_status()
    payload = response.json()
    expected = {
        "status": "ok",
        "ready": True,
        "name": SERVER_NAME,
        "version": __version__,
        "transport": "http",
    }
    if payload != expected:
        raise AssertionError(f"health payload {payload!r} does not match {expected!r}")
    return payload


async def _run(mcp_url: str) -> tuple[list[str], int, str]:
    transport = StreamableHttpTransport(url=mcp_url)
    async with Client(transport) as live_client:
        live_tools = await live_client.list_tools()
        sectors = _payload(await live_client.call_tool("list_sectors", {}))
        search = _payload(await live_client.call_tool("search_symbol", {"query": "OGDC"}))

    async with Client(create_server()) as memory_client:
        memory_tools = await memory_client.list_tools()

    live_names = {tool.name for tool in live_tools}
    memory_names = {tool.name for tool in memory_tools}
    if live_names != memory_names:
        raise AssertionError(
            f"live tools {sorted(live_names)} do not match stdio tools {sorted(memory_names)}"
        )
    missing = REQUIRED_TOOLS - live_names
    if missing:
        raise AssertionError(f"endpoint is missing tools: {sorted(missing)}")

    memory_by_name = {tool.name: tool for tool in memory_tools}
    for tool in live_tools:
        expected = _signature(memory_by_name[tool.name])
        actual = _signature(tool)
        if actual != expected:
            raise AssertionError(
                f"tool {tool.name!r} differs between HTTP and stdio: "
                f"expected {expected!r}, got {actual!r}"
            )

    if sectors.get("ok") is not True:
        raise AssertionError(f"list_sectors failed: {sectors.get('error')!r}")
    sector_names = sectors.get("sectors") or []
    if not sector_names:
        raise AssertionError("list_sectors returned no sectors")

    results = search.get("results") or []
    resolved = next(
        (item.get("symbol") for item in results if item.get("symbol") == "OGDC"),
        None,
    )
    if resolved != "OGDC":
        raise AssertionError(f"search_symbol('OGDC') did not resolve OGDC: {results!r}")

    return sorted(live_names), len(sector_names), str(resolved)


def _main(url: str) -> int:
    base, health_url, mcp_url = derive_urls(url)
    health = check_health(health_url)
    tools, sector_count, symbol = asyncio.run(_run(mcp_url))

    print("OK: psx-mcp Streamable HTTP smoke passed")
    print(f"  base: {base}")
    print(f"  health: {health['status']} (ready={health['ready']}, version={health['version']})")
    print(f"  tools: {', '.join(tools)}")
    print("  schema parity: names, descriptions, and input schemas match stdio")
    print(f"  list_sectors: {sector_count} sectors")
    print(f"  search_symbol: resolved {symbol}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "url",
        help="Base endpoint (http://host:port) or MCP URL (http://host:port/mcp)",
    )
    args = parser.parse_args(argv)

    try:
        return _main(args.url)
    except Exception as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
