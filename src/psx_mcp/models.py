"""Canonical domain models for tool outputs.

Source payloads are validated into these models at the data-access boundary;
raw portal field names never reach the MCP tool output.
"""

from datetime import datetime

from pydantic import BaseModel

from psx_mcp.errors import ToolError


class SourceRef(BaseModel):
    """Where a response's data came from."""

    name: str
    url: str


class Disclaimer(BaseModel):
    """Disclosure flags attached to every response."""

    not_investment_advice: bool = True
    data_may_be_delayed: bool = True
    text: str = (
        "Not investment advice. Data may be delayed and is provided for "
        "informational purposes only."
    )


class Quote(BaseModel):
    """A last-session quote for one PSX symbol."""

    symbol: str
    name: str
    sector: str
    price: float
    change: float
    change_percent: float
    open: float
    high: float
    low: float
    volume: int
    previous_close: float
    data_timestamp: datetime


class ResponseMeta(BaseModel):
    """Freshness, provenance, and disclosure metadata."""

    source: SourceRef
    fetched_at: datetime
    data_timestamp: datetime | None = None
    data_age_seconds: int | None = None
    is_stale: bool | None = None
    freshness_note: str | None = None
    disclaimer: Disclaimer = Disclaimer()


class QuoteResponse(BaseModel):
    """Envelope returned by ``get_quote``: either a quote or a typed error."""

    ok: bool
    quote: Quote | None = None
    error: ToolError | None = None
    meta: ResponseMeta
