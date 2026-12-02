"""PSX MCP server package."""

from importlib.metadata import PackageNotFoundError, version

DISTRIBUTION_NAME = "psx-mcp-harness"

try:
    __version__ = version(DISTRIBUTION_NAME)
except PackageNotFoundError:  # pragma: no cover - only when the project is not installed
    __version__ = "0.0.0+unknown"

__all__ = ["DISTRIBUTION_NAME", "__version__"]
