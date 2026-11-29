"""Canonical domain models for tool outputs.

Source payloads are validated into these models at the data-access boundary;
raw portal field names never reach the MCP tool output.
"""

from datetime import datetime
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, Field, model_validator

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


class CacheStatus(StrEnum):
    """How a response's data related to the in-memory cache."""

    HIT = "hit"
    MISS = "miss"
    STALE = "stale"


class CacheInfo(BaseModel):
    """Cache outcome exposed in response metadata."""

    status: CacheStatus
    age_seconds: int | None = None
    ttl_seconds: int | None = None


class ResponseMeta(BaseModel):
    """Freshness, provenance, cache, and disclosure metadata."""

    source: SourceRef
    fetched_at: datetime
    data_timestamp: datetime | None = None
    data_age_seconds: int | None = None
    is_stale: bool | None = None
    freshness_note: str | None = None
    cache: CacheInfo | None = None
    disclaimer: Disclaimer = Disclaimer()


class QuoteResponse(BaseModel):
    """Envelope returned by ``get_quote``: either a quote or a typed error."""

    ok: bool
    quote: Quote | None = None
    error: ToolError | None = None
    meta: ResponseMeta


class MatchType(StrEnum):
    """How a search query matched a symbol, strongest first."""

    EXACT_TICKER = "exact_ticker"
    TICKER_PREFIX = "ticker_prefix"
    NAME_PREFIX = "name_prefix"
    FUZZY = "fuzzy"


class SymbolEntry(BaseModel):
    """One KSE-100 constituent from the canonical symbol index."""

    symbol: str = Field(pattern=r"^[A-Z0-9]+$")
    name: str = Field(min_length=1)
    sector: str | None = None


class SymbolIndexSources(BaseModel):
    """Where the committed symbol index was captured from."""

    constituents: str
    sectors: str


class SymbolIndex(BaseModel):
    """Versioned, committed KSE-100 symbol dataset."""

    version: str
    captured_at: datetime
    row_count: int
    sources: SymbolIndexSources
    symbols: list[SymbolEntry]

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        if not self.symbols:
            raise ValueError("symbol index is empty")
        if self.row_count != len(self.symbols):
            raise ValueError(
                f"row_count {self.row_count} does not match {len(self.symbols)} symbols"
            )
        if len({entry.symbol for entry in self.symbols}) != len(self.symbols):
            raise ValueError("symbol index contains duplicate tickers")
        return self


class SectorTaxonomySources(BaseModel):
    """Where the committed sector taxonomy was derived from."""

    sectors: str
    note: str


class SectorTaxonomy(BaseModel):
    """Versioned, committed canonical PSX sector names."""

    version: str
    captured_at: datetime
    sector_count: int
    sources: SectorTaxonomySources
    sectors: list[str]

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        if not self.sectors:
            raise ValueError("sector taxonomy is empty")
        if self.sector_count != len(self.sectors):
            raise ValueError(
                f"sector_count {self.sector_count} does not match {len(self.sectors)} sectors"
            )
        if len(set(self.sectors)) != len(self.sectors):
            raise ValueError("sector taxonomy contains duplicate names")
        if self.sectors != sorted(self.sectors):
            raise ValueError("sector taxonomy is not sorted")
        if any(name != name.strip() or name != name.upper() for name in self.sectors):
            raise ValueError("sector names must be canonical uppercase")
        return self


class SymbolMatch(SymbolEntry):
    """A symbol that matched a query, with its match tier and tier-local score."""

    match_type: MatchType
    score: float = Field(ge=0.0, le=1.0)


class SymbolSearchResponse(BaseModel):
    """Envelope returned by ``search_symbol``; an empty result is valid."""

    ok: bool
    query: str
    results: list[SymbolMatch]
    count: int
    error: ToolError | None = None
    meta: ResponseMeta


class SectorListResponse(BaseModel):
    """Envelope returned by ``list_sectors``."""

    ok: bool
    sectors: list[str]
    count: int
    error: ToolError | None = None
    meta: ResponseMeta
