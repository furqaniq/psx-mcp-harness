"""Live, scheduled reliability cases against real PSX surfaces.

Each case is marked ``live`` with a tool, case id, and description so the
results writer and CI name the source and case on failure. The default offline
run excludes every test in this directory via ``addopts = -m "not live"``.
"""

import math
import os

import pytest

from psx_mcp.harness.live import (
    QuoteOutcome,
    check_kse100_snapshot,
    check_sector_sanity,
    compare_prices,
    summarize_coverage,
)
from psx_mcp.models import CompanyFinancials, KSE100Snapshot, MarketSummarySnapshot
from psx_mcp.sectors import load_taxonomy
from psx_mcp.sources.company_financials import PE_PLAUSIBLE_MAX
from psx_mcp.tools.sectors import compute_sector_performance

DRIFT_SAMPLE = (
    "OGDC",
    "PPL",
    "MARI",
    "MCB",
    "UBL",
    "HBL",
    "LUCK",
    "ENGRO",
    "FFC",
    "EFERT",
    "PSO",
    "HUBC",
)


def env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    return default if not raw else float(raw)


def env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    return default if not raw else int(raw)


@pytest.mark.live(
    tool="get_quote",
    case="live.kse100_coverage",
    description="Every committed KSE-100 symbol yields a parsed company-page quote",
)
def test_kse100_quote_coverage(
    live_quotes: dict[str, QuoteOutcome],
    coverage_symbols: tuple[str, ...],
) -> None:
    outcomes = {symbol: result.error for symbol, result in live_quotes.items()}
    report = summarize_coverage(coverage_symbols, outcomes)
    minimum = env_float("PSX_LIVE_COVERAGE_MIN_PASS_PERCENT", 95.0)

    print(report.summary())
    assert report.attempted == len(coverage_symbols), (
        f"{report.summary()}; the fixture attempted a different symbol set"
    )
    assert report.pass_percent is not None, report.summary()
    assert report.pass_percent >= minimum, (
        f"{report.summary()}; required >= {minimum:.1f}%; failures: {report.failure_detail()}"
    )


@pytest.mark.live(
    tool="get_quote",
    case="live.cross_source_drift",
    description="Data Portal quotes stay within tolerance of the main-site market summary",
)
def test_cross_source_price_drift(
    live_quotes: dict[str, QuoteOutcome],
    market_summary: MarketSummarySnapshot,
) -> None:
    primary = {
        symbol: result.price for symbol, result in live_quotes.items() if result.price is not None
    }
    secondary = {row.symbol: row.price for row in market_summary.rows}
    available = sorted(primary)
    limit = env_int("PSX_LIVE_DRIFT_SAMPLE", 10)
    sample = [symbol for symbol in DRIFT_SAMPLE if symbol in primary][:limit]
    if len(sample) < limit:
        sample.extend(symbol for symbol in available if symbol not in sample)
        sample = sample[:limit]

    print(f"drift sample: {', '.join(sample) if sample else 'none'}")
    assert sample, "no symbol produced a primary quote for the drift check"

    report = compare_prices(
        primary,
        secondary,
        symbols=sample,
        absolute_tolerance=env_float("PSX_LIVE_DRIFT_ABSOLUTE", 0.50),
        relative_tolerance=env_float("PSX_LIVE_DRIFT_RELATIVE", 0.01),
    )
    print(report.summary())
    assert not report.missing, f"symbols missing from a source: {report.missing}"
    assert not report.violations, f"{report.summary()}; {report.violation_detail()}"


@pytest.mark.live(
    tool="get_company_financials",
    case="live.large_cap_financials",
    description="Large-cap company pages still expose plausible EPS, P/E, and market cap",
)
def test_large_cap_financials_spot_check(
    financials_results: dict[str, CompanyFinancials | str],
) -> None:
    failures: list[str] = []
    for symbol, result in financials_results.items():
        if not isinstance(result, CompanyFinancials):
            failures.append(f"{symbol}: {result}")
            continue
        if result.symbol != symbol:
            failures.append(f"{symbol}: parsed as {result.symbol}")
            continue
        problems = _financials_problems(result)
        if problems:
            failures.append(f"{symbol}: {'; '.join(problems)}")

    print(f"financials cases: {len(financials_results)}")
    assert financials_results, "no financials symbols were configured"
    assert not failures, (
        f"{len(failures)}/{len(financials_results)} financials cases failed: "
        + " | ".join(failures)
    )


@pytest.mark.live(
    tool="get_sector_performance",
    case="live.sector_index_sanity",
    description="Live KSE-100 rows produce complete, plausible sector aggregates",
)
def test_sector_index_sanity(kse100_snapshot: KSE100Snapshot) -> None:
    taxonomy = load_taxonomy()
    performances = [
        performance
        for sector in taxonomy.sectors
        if (performance := compute_sector_performance(sector, kse100_snapshot)) is not None
    ]
    max_change = env_float("PSX_LIVE_SECTOR_MAX_CHANGE_PERCENT", 15.0)

    snapshot_findings = check_kse100_snapshot(kse100_snapshot)
    sector_findings = check_sector_sanity(
        performances,
        max_abs_change_percent=max_change,
    )

    print(
        f"KSE-100 constituents: {len(kse100_snapshot.constituents)}; "
        f"sectors with constituents: {len(performances)}"
    )
    assert not snapshot_findings, "KSE-100 snapshot: " + "; ".join(
        finding.describe() for finding in snapshot_findings
    )
    assert performances, "no KSE-100 sector could be aggregated"
    assert not sector_findings, "sector sanity: " + "; ".join(
        finding.describe() for finding in sector_findings
    )


def _financials_problems(financials: CompanyFinancials) -> list[str]:
    problems: list[str] = []
    if not financials.symbol.strip():
        problems.append("empty symbol")
    if not financials.name.strip():
        problems.append("empty company name")
    if not financials.sector.strip():
        problems.append("empty sector")
    if not financials.eps_ttm_basis.strip():
        problems.append("empty eps_ttm_basis")
    if financials.eps_ttm is None and financials.eps_latest_annual is None:
        problems.append("no EPS figure")

    for field, value in (
        ("eps_ttm", financials.eps_ttm),
        ("eps_latest_quarter", financials.eps_latest_quarter),
        ("eps_latest_annual", financials.eps_latest_annual),
        ("pe_ratio_ttm", financials.pe_ratio_ttm),
        ("market_cap", financials.market_cap),
    ):
        if value is not None and not math.isfinite(value):
            problems.append(f"{field} is not finite")

    if financials.pe_ratio_ttm is not None and not (
        0 <= financials.pe_ratio_ttm <= PE_PLAUSIBLE_MAX
    ):
        problems.append(f"P/E {financials.pe_ratio_ttm} is outside 0..{PE_PLAUSIBLE_MAX}")
    if financials.market_cap is not None and financials.market_cap <= 0:
        problems.append(f"market_cap {financials.market_cap} is not positive")
    if any(not missing.reason.strip() for missing in financials.missing_fields):
        problems.append("a missing field has no reason")
    return problems
