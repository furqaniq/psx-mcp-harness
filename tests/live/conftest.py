"""Session fixtures for the live suite.

The fixtures fetch each surface once per run, so the coverage and drift cases
share the same company-page pass and the daily job stays low-volume. Fetching
happens in ``asyncio.run`` because the fixtures are synchronous: the tests
themselves do not need an event loop, and the socket guard already allows
network access for live-marked tests.
"""

import asyncio
import os

import pytest

from psx_mcp.harness.live import QuoteOutcome
from psx_mcp.models import CompanyFinancials, KSE100Snapshot, MarketSummarySnapshot
from psx_mcp.sources.company_financials import PSXFinancialsSource
from psx_mcp.sources.kse100 import KSE100Source
from psx_mcp.sources.market_summary import PSXMarketSummarySource
from psx_mcp.sources.psx_portal import PSXPortalSource
from psx_mcp.symbols import load_index

DEFAULT_FINANCIALS_SYMBOLS = ("OGDC", "LUCK", "MCB", "ENGRO", "FFC")


def env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if not raw:
        return default
    value = int(raw)
    if value < 1:
        raise ValueError(f"{name} must be at least 1, got {value}")
    return value


def describe_error(exc: BaseException) -> str:
    """Keep the error type and a short message, never a raw payload."""
    text = " ".join(str(exc).split())
    return f"{type(exc).__name__}: {text[:300]}" if text else type(exc).__name__


async def _fetch_quotes(symbols: tuple[str, ...]) -> dict[str, QuoteOutcome]:
    source = PSXPortalSource()
    results: dict[str, QuoteOutcome] = {}
    try:
        for symbol in symbols:
            try:
                quote = await source.get_quote(symbol)
            except Exception as exc:
                results[symbol] = QuoteOutcome(error=describe_error(exc))
            else:
                results[symbol] = QuoteOutcome(price=quote.price)
    finally:
        await source.aclose()
    return results


async def _fetch_market_summary() -> MarketSummarySnapshot:
    source = PSXMarketSummarySource()
    try:
        return await source.get_market_summary()
    finally:
        await source.aclose()


async def _fetch_kse100() -> KSE100Snapshot:
    source = KSE100Source()
    try:
        return await source.get_kse100_snapshot()
    finally:
        await source.aclose()


async def _fetch_financials(
    symbols: tuple[str, ...],
) -> dict[str, CompanyFinancials | str]:
    source = PSXFinancialsSource()
    results: dict[str, CompanyFinancials | str] = {}
    try:
        for symbol in symbols:
            try:
                results[symbol] = await source.get_financials(symbol)
            except Exception as exc:
                results[symbol] = describe_error(exc)
    finally:
        await source.aclose()
    return results


@pytest.fixture(scope="session")
def coverage_symbols() -> tuple[str, ...]:
    """The committed KSE-100 universe, optionally limited for local runs."""
    symbols = tuple(entry.symbol for entry in load_index().symbols)
    return symbols[: env_int("PSX_LIVE_COVERAGE_LIMIT", len(symbols))]


@pytest.fixture(scope="session")
def live_quotes(coverage_symbols: tuple[str, ...]) -> dict[str, QuoteOutcome]:
    """One company-page quote attempt per coverage symbol."""
    return asyncio.run(_fetch_quotes(coverage_symbols))


@pytest.fixture(scope="session")
def market_summary() -> MarketSummarySnapshot:
    """The main-site market summary used as the second price surface."""
    return asyncio.run(_fetch_market_summary())


@pytest.fixture(scope="session")
def kse100_snapshot() -> KSE100Snapshot:
    """The live KSE-100 constituent table used for sector sanity."""
    return asyncio.run(_fetch_kse100())


@pytest.fixture(scope="session")
def financials_results() -> dict[str, CompanyFinancials | str]:
    """Live financials for a small set of large caps."""
    raw = os.environ.get("PSX_LIVE_FINANCIALS_SYMBOLS")
    symbols = (
        tuple(part.strip().upper() for part in raw.split(",") if part.strip())
        if raw
        else DEFAULT_FINANCIALS_SYMBOLS
    )
    return asyncio.run(_fetch_financials(symbols))
