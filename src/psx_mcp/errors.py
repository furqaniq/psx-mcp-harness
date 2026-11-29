"""Typed errors shared by the source clients and the MCP tool layer."""

from enum import StrEnum

from pydantic import BaseModel


class ErrorKind(StrEnum):
    """Machine-readable failure kinds returned to MCP clients."""

    UNKNOWN_SYMBOL = "unknown_symbol"
    UNKNOWN_SECTOR = "unknown_sector"
    EMPTY_SECTOR = "empty_sector"
    SOURCE_UNAVAILABLE = "source_unavailable"
    RATE_LIMITED = "rate_limited"
    ROBOTS_DENIED = "robots_denied"
    PARSE_FAILURE = "parse_failure"


class ToolError(BaseModel):
    """Serialized error carried in a tool response envelope."""

    kind: ErrorKind
    message: str


class QuoteSourceError(Exception):
    """Raised by a quote source when it cannot return a validated quote."""

    def __init__(self, kind: ErrorKind, message: str) -> None:
        super().__init__(message)
        self.kind = kind
