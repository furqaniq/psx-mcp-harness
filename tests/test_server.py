import json

from fastmcp import Client

from psx_mcp.server import create_server


async def test_server_exposes_documented_get_quote_tool() -> None:
    async with Client(create_server()) as client:
        tools = await client.list_tools()

    tool = next(candidate for candidate in tools if candidate.name == "get_quote")
    assert tool.description is not None
    assert "PSX" in tool.description
    assert tool.input_schema["properties"]["symbol"]["type"] == "string"
    assert tool.input_schema["required"] == ["symbol"]

    output_schema = tool.output_schema
    assert output_schema is not None
    assert {"ok", "quote", "error", "meta"} <= set(output_schema["properties"])

    documented = json.dumps(output_schema)
    for kind in (
        "unknown_symbol",
        "source_unavailable",
        "rate_limited",
        "robots_denied",
        "parse_failure",
    ):
        assert kind in documented


async def test_server_exposes_documented_search_symbol_tool() -> None:
    async with Client(create_server()) as client:
        tools = await client.list_tools()

    assert {"get_quote", "search_symbol"} <= {candidate.name for candidate in tools}

    tool = next(candidate for candidate in tools if candidate.name == "search_symbol")
    assert tool.description is not None
    assert "KSE-100" in tool.description
    assert tool.input_schema["properties"]["query"]["type"] == "string"
    assert tool.input_schema["required"] == ["query"]

    output_schema = tool.output_schema
    assert output_schema is not None
    assert {"ok", "query", "results", "count", "error", "meta"} <= set(output_schema["properties"])

    documented = json.dumps(output_schema)
    for match_type in ("exact_ticker", "ticker_prefix", "name_prefix", "fuzzy"):
        assert match_type in documented


async def test_server_exposes_list_sectors_tool() -> None:
    async with Client(create_server()) as client:
        tools = await client.list_tools()

    assert {"get_quote", "search_symbol", "list_sectors"} <= {tool.name for tool in tools}

    tool = next(candidate for candidate in tools if candidate.name == "list_sectors")
    assert tool.description is not None
    assert "PSX" in tool.description
    assert tool.input_schema.get("properties", {}) == {}
    assert tool.input_schema.get("required", []) == []

    output_schema = tool.output_schema
    assert output_schema is not None
    assert {"ok", "sectors", "count", "error", "meta"} <= set(output_schema["properties"])


async def test_server_exposes_documented_get_company_financials_tool() -> None:
    async with Client(create_server()) as client:
        tools = await client.list_tools()

    assert {"get_quote", "get_company_financials"} <= {tool.name for tool in tools}

    tool = next(candidate for candidate in tools if candidate.name == "get_company_financials")
    assert tool.description is not None
    assert "financial" in tool.description.lower()
    assert tool.input_schema["properties"]["symbol"]["type"] == "string"
    assert tool.input_schema["required"] == ["symbol"]

    output_schema = tool.output_schema
    assert output_schema is not None
    assert {"ok", "financials", "error", "meta"} <= set(output_schema["properties"])

    documented = json.dumps(output_schema)
    for field in (
        "eps_ttm",
        "eps_latest_quarter",
        "eps_latest_annual",
        "pe_ratio_ttm",
        "dividend_yield",
        "last_dividend",
        "market_cap",
        "book_value_per_share",
        "missing_fields",
    ):
        assert field in documented
    for kind in ("unknown_symbol", "source_unavailable", "parse_failure"):
        assert kind in documented


async def test_server_exposes_documented_get_sector_performance_tool() -> None:
    async with Client(create_server()) as client:
        tools = await client.list_tools()

    assert {"get_quote", "search_symbol", "list_sectors", "get_sector_performance"} <= {
        tool.name for tool in tools
    }

    tool = next(candidate for candidate in tools if candidate.name == "get_sector_performance")
    assert tool.description is not None
    assert "KSE-100" in tool.description
    assert tool.input_schema["properties"]["sector"]["type"] == "string"
    assert tool.input_schema["required"] == ["sector"]

    output_schema = tool.output_schema
    assert output_schema is not None
    assert {"ok", "performance", "error", "meta"} <= set(output_schema["properties"])

    documented = json.dumps(output_schema)
    for field in (
        "constituent_count",
        "advancers",
        "decliners",
        "unchanged",
        "weighted_change_percent",
        "contribution_points",
        "total_volume",
        "top_gainers",
        "top_losers",
    ):
        assert field in documented
    for kind in ("unknown_sector", "empty_sector", "source_unavailable", "parse_failure"):
        assert kind in documented
