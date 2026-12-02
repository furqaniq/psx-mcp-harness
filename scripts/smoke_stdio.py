#!/usr/bin/env python3
"""Smoke-test an installed ``psx-mcp`` executable over MCP stdio.

Usage:
    uv run python scripts/smoke_stdio.py /path/to/venv/bin/psx-mcp

This launches the installed console script, lists its tools, and calls the two
offline tools to prove the packaged data files load. Network tools are never
called.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.metadata as package_metadata
import sys
import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from fastmcp import Client
from fastmcp.client.transports import StdioTransport

REPO_ROOT = Path(__file__).resolve().parents[1]
SERVER_NAME = "psx-mcp"
REQUIRED_TOOLS = {
    "get_company_financials",
    "get_quote",
    "get_sector_performance",
    "list_sectors",
    "search_symbol",
}


def distribution_details() -> tuple[str, str]:
    """Return the distribution name and version from project metadata."""
    pyproject = REPO_ROOT / "pyproject.toml"
    if pyproject.is_file():
        project = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]
        name = str(project["name"])
        return name, package_metadata.version(name)

    # Copied-out script fallback: find the distribution that ships psx_mcp.
    for distribution in package_metadata.distributions():
        name = distribution.metadata.get("Name")
        files = distribution.files or []
        if name and any(str(item).startswith("psx_mcp/") for item in files):
            return name, distribution.version
    raise RuntimeError("Could not determine the psx_mcp distribution from metadata")


def _payload(result: Any) -> dict[str, Any]:
    structured = result.structured_content
    if not isinstance(structured, dict):
        raise AssertionError("tool response has no structured content")
    return structured


async def _run(executable: str, expected_version: str) -> tuple[str, str, set[str], int, str]:
    transport = StdioTransport(command=executable, args=[])
    async with Client(transport) as client:
        tools = await client.list_tools()
        server_info = client.server_info
        sectors = _payload(await client.call_tool("list_sectors", {}))
        search = _payload(await client.call_tool("search_symbol", {"query": "OGDC"}))

    if server_info is None:
        raise AssertionError("server did not report serverInfo")
    if server_info.name != SERVER_NAME:
        raise AssertionError(f"serverInfo.name is {server_info.name!r}, expected {SERVER_NAME!r}")
    version = server_info.version
    if not isinstance(version, str) or not version.strip():
        raise AssertionError(f"serverInfo.version is not a non-empty string: {version!r}")
    if version != expected_version:
        raise AssertionError(
            f"serverInfo.version is {version!r}, installed metadata says {expected_version!r}"
        )

    names = {tool.name for tool in tools}
    missing = REQUIRED_TOOLS - names
    if missing:
        raise AssertionError(f"server is missing tools: {sorted(missing)}")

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

    return SERVER_NAME, version, names, len(sector_names), str(resolved)


async def _main(executable: str, distribution_name: str, expected_version: str) -> int:
    name, version, tools, sector_count, symbol = await _run(executable, expected_version)
    print("OK: psx-mcp stdio smoke passed")
    print(f"  distribution: {distribution_name} {expected_version}")
    print(f"  name: {name}")
    print(f"  version: {version}")
    print(f"  tools: {', '.join(sorted(tools))}")
    print(f"  list_sectors: {sector_count} sectors")
    print(f"  search_symbol: resolved {symbol}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "executable",
        type=Path,
        help="Path to the installed psx-mcp console script (for example venv/bin/psx-mcp)",
    )
    args = parser.parse_args(argv)

    executable = args.executable.resolve()
    if not executable.is_file():
        print(f"FAILED: executable not found: {executable}", file=sys.stderr)
        return 1

    try:
        distribution_name, expected_version = distribution_details()
        return asyncio.run(_main(str(executable), distribution_name, expected_version))
    except Exception as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
