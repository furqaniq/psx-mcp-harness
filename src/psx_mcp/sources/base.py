"""Narrow, source-agnostic data-access interface."""

from typing import Protocol

from psx_mcp.models import KSE100Snapshot, Quote, SourceRef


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
