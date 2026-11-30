"""Narrow, source-agnostic data-access interface."""

from typing import Protocol

from psx_mcp.models import (
    CompanyFinancials,
    FilingFinancials,
    KSE100Snapshot,
    Quote,
    SourceRef,
)


class QuoteSource(Protocol):
    """A source that can resolve one symbol to a validated quote."""

    def source_ref(self, symbol: str) -> SourceRef:
        """Return provenance for the source that answers ``symbol``."""
        ...

    async def get_quote(self, symbol: str) -> Quote:
        """Return the quote for ``symbol`` or raise :class:`QuoteSourceError`."""
        ...


class SectorSource(Protocol):
    """A source that can return the KSE-100 constituent table."""

    def source_ref(self) -> SourceRef:
        """Return provenance for the KSE-100 constituents page."""
        ...

    async def get_kse100_snapshot(self) -> KSE100Snapshot:
        """Return a validated snapshot or raise :class:`QuoteSourceError`."""
        ...


class FinancialsSource(Protocol):
    """A source that can resolve one symbol to validated company financials."""

    def source_ref(self, symbol: str) -> SourceRef:
        """Return provenance for the page that answers ``symbol``."""
        ...

    async def get_financials(self, symbol: str) -> CompanyFinancials:
        """Return financials for ``symbol`` or raise :class:`QuoteSourceError`."""
        ...


class FilingSource(Protocol):
    """A source that can resolve one symbol to values from a financial filing."""

    def source_ref(self, symbol: str) -> SourceRef:
        """Return provenance for the filing that answers ``symbol``."""
        ...

    async def get_filing_financials(self, symbol: str) -> FilingFinancials | None:
        """Return filing values, or ``None`` when ``symbol`` is not indexed.

        Raise :class:`QuoteSourceError` for a corrupt PDF, missing anchors, or a
        transport failure. A registry miss is not an error.
        """
        ...
