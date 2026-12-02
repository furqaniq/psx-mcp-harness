"""In-memory MCP bridge: read the real server's tool schemas without a transport.

The eval never calls a data tool; it only lists what the server exposes so the
model is prompted with the same names, descriptions, and JSON schemas a real MCP
client would see.
"""

from dataclasses import dataclass
from typing import Any

from fastmcp import Client, FastMCP

from psx_mcp.server import create_server


@dataclass(frozen=True)
class ToolSchema:
    """One tool exactly as the MCP server advertises it."""

    name: str
    description: str
    input_schema: dict[str, Any]


async def list_tool_schemas(server: FastMCP | None = None) -> list[ToolSchema]:
    """List the server's real tools through ``fastmcp.Client``; never call them."""
    active_server = server if server is not None else create_server()
    async with Client(active_server) as client:
        tools = await client.list_tools()

    return [
        ToolSchema(
            name=tool.name,
            description=tool.description or "",
            input_schema=dict(tool.input_schema),
        )
        for tool in tools
    ]
