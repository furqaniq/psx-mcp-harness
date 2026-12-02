"""Canonical domain models for tool outputs.

Source payloads are validated into these models at the data-access boundary;
raw portal field names never reach the MCP tool output.
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Literal, Self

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


class KSE100Constituent(BaseModel):
    """One row of the KSE-100 constituents table, in domain terms."""

    symbol: str = Field(pattern=r"^[A-Z0-9]+$")
    name: str = Field(min_length=1)
    previous_close: float = Field(ge=0)
    price: float = Field(ge=0)
    change: float
    change_percent: float
    index_weight_percent: float = Field(ge=0)
    index_points: float
    volume: int = Field(ge=0)


class KSE100Snapshot(BaseModel):
    """A parsed KSE-100 constituent table and its page timestamp, if any."""

    constituents: list[KSE100Constituent]
    page_timestamp: datetime | None = None

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        if not self.constituents:
            raise ValueError("KSE-100 snapshot is empty")
        if len({row.symbol for row in self.constituents}) != len(self.constituents):
            raise ValueError("KSE-100 snapshot contains duplicate tickers")
        return self


class MarketSummaryRow(BaseModel):
    """One symbol row from the PSX main-site market summary.

    This is the second PSX surface used only for cross-checking the Data Portal
    quote. Contract symbols (for example ``AICL-DEC``) keep their hyphen so the
    parser can carry the whole page without pretending they are spot tickers.
    """

    symbol: str = Field(pattern=r"^[A-Z0-9][A-Z0-9-]*$")
    name: str = Field(min_length=1)
    previous_close: float = Field(ge=0)
    open: float = Field(ge=0)
    high: float = Field(ge=0)
    low: float = Field(ge=0)
    price: float = Field(ge=0)
    change: float
    volume: int = Field(ge=0)


class MarketSummarySnapshot(BaseModel):
    """Parsed main-site market summary across its sector tables."""

    rows: list[MarketSummaryRow]
    sector_tables: int = Field(ge=1)

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        if not self.rows:
            raise ValueError("market summary snapshot is empty")
        if len({row.symbol for row in self.rows}) != len(self.rows):
            raise ValueError("market summary snapshot contains duplicate tickers")
        return self


class SectorMover(BaseModel):
    """A notable gainer or loser inside a sector."""

    symbol: str
    name: str
    price: float
    change: float
    change_percent: float


class SectorPerformance(BaseModel):
    """Aggregate day performance for one sector, derived from KSE-100 rows.

    PSX does not publish a per-sector index level, so ``index_value``,
    ``index_change``, and ``index_change_percent`` are always ``None`` rather
    than estimated from constituent weights. The two note fields explain that
    choice and how the weighted change was calculated.
    """

    sector: str
    constituent_count: int = Field(ge=1)
    advancers: int = Field(ge=0)
    decliners: int = Field(ge=0)
    unchanged: int = Field(ge=0)
    weighted_change_percent: float
    weighting_method: Literal["index_weight", "simple_average"]
    contribution_points: float
    total_volume: int = Field(ge=0)
    index_value: float | None = None
    index_change: float | None = None
    index_change_percent: float | None = None
    index_level_note: str
    calculation_note: str
    top_gainers: list[SectorMover]
    top_losers: list[SectorMover]

    @model_validator(mode="after")
    def _check_counts(self) -> Self:
        if self.advancers + self.decliners + self.unchanged != self.constituent_count:
            raise ValueError("advancer/decliner/unchanged counts do not sum to constituent_count")
        return self


class SectorPerformanceResponse(BaseModel):
    """Envelope returned by ``get_sector_performance``."""

    ok: bool
    performance: SectorPerformance | None = None
    error: ToolError | None = None
    meta: ResponseMeta


class MissingField(BaseModel):
    """Why one financial figure is ``null`` rather than a guessed value."""

    field: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class FilingStatus(StrEnum):
    """Outcome of optional filing enrichment for one company."""

    PARSED = "parsed"
    NOT_INDEXED = "not_indexed"
    PARSE_FAILURE = "parse_failure"
    SOURCE_UNAVAILABLE = "source_unavailable"


class FilingInfo(BaseModel):
    """Whether a PDF filing enriched the structured financials, and from where.

    ``fields_used`` names the financial fields whose values came from the
    filing. ``notes`` carries provenance and cross-check notes, such as a live
    market cap disagreeing with a period-end prose figure; a disagreement is
    never used to overwrite a page value.
    """

    source: SourceRef
    status: FilingStatus
    period_label: str | None = None
    period_end: date | None = None
    fields_used: list[str] = Field(default_factory=list)
    error: ToolError | None = None
    notes: list[str] = Field(default_factory=list)


class FilingFinancials(BaseModel):
    """Values parsed from one PSX financial-statement PDF.

    Required fields come from mandatory statement anchors and are validated
    before this model is built. Optional fields are ``None`` with a reason in
    ``missing_fields`` rather than a guessed value.
    """

    symbol: str
    period_end: date
    period_label: str
    eps_current_quarter: float
    eps_year_ago_quarter: float
    eps_annual: float | None = None
    pe_inputs_note: str
    dividend_per_share: float | None = None
    market_cap: float | None = None
    market_cap_as_of: date | None = None
    market_cap_note: str | None = None
    shares_outstanding: int | None = None
    total_equity: float
    book_value_per_share: float | None = None
    book_value_note: str | None = None
    missing_fields: list[MissingField] = Field(default_factory=list)
    source: SourceRef
    document_title: str | None = None
    announced_on: date | None = None
    notes: list[str] = Field(default_factory=list)


class CompanyFinancials(BaseModel):
    """Published and explicitly derived fundamentals for one PSX company.

    ``eps_ttm`` is the only derived figure: it is rolled forward from the
    latest annual EPS using the published quarterly EPS rows and is never
    replaced by the annual figure. Every other nullable field is ``None``
    with a matching entry in ``missing_fields`` rather than a guess.
    """

    symbol: str
    name: str
    sector: str
    eps_ttm: float | None = None
    eps_ttm_basis: str
    eps_latest_quarter: float | None = None
    eps_latest_quarter_label: str | None = None
    eps_latest_annual: float | None = None
    eps_latest_annual_fiscal_year: int | None = None
    pe_ratio_ttm: float | None = None
    dividend_yield: float | None = None
    last_dividend: float | None = None
    market_cap: float | None = None
    market_cap_unit: str = "PKR"
    market_cap_note: str | None = None
    shares_outstanding: int | None = None
    book_value_per_share: float | None = None
    data_timestamp: datetime | None = None
    missing_fields: list[MissingField] = Field(default_factory=list)
    # Omitted from the serialized payload when no filing source is configured,
    # so responses stay byte-identical to the pre-enrichment contract.
    filing: FilingInfo | None = Field(default=None, exclude_if=lambda value: value is None)


class CompanyFinancialsResponse(BaseModel):
    """Envelope returned by ``get_company_financials``."""

    ok: bool
    financials: CompanyFinancials | None = None
    error: ToolError | None = None
    meta: ResponseMeta
