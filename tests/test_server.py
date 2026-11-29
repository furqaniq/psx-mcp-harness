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
    for kind in ("unknown_symbol", "source_unavailable", "parse_failure"):
        assert kind in documented
