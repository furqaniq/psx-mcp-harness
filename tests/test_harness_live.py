"""Unit tests for the pure live-suite scoring helpers."""

import pytest

from psx_mcp.harness.live import (
    check_kse100_snapshot,
    check_sector_sanity,
    compare_prices,
    summarize_coverage,
)
from psx_mcp.models import KSE100Constituent, KSE100Snapshot, SectorPerformance


def test_coverage_reports_pass_count_and_percentage() -> None:
    report = summarize_coverage(
        ["OGDC", "MCB", "LUCK", "ABL"],
        {"OGDC": None, "MCB": None, "LUCK": "QuoteSourceError: parse_failure", "ABL": None},
    )

    assert report.attempted == 4
    assert len(report.passed) == 3
    assert len(report.failures) == 1
    assert report.pass_rate == pytest.approx(0.75)
    assert report.pass_percent == pytest.approx(75.0)
    assert "3/4" in report.summary()
    assert "75.0%" in report.summary()


def test_coverage_reports_unattempted_symbols_as_skipped() -> None:
    report = summarize_coverage(["OGDC", "MCB"], {})

    assert report.attempted == 0
    assert report.pass_rate is None
    assert report.pass_percent is None
    assert report.skipped == ("OGDC", "MCB")
    assert "n/a" in report.summary()


def test_coverage_rejects_unknown_and_duplicate_symbols() -> None:
    with pytest.raises(ValueError, match="outside the universe"):
        summarize_coverage(["OGDC"], {"MCB": None})

    with pytest.raises(ValueError, match="duplicate"):
        summarize_coverage(["OGDC", "ogdc"], {})


def test_coverage_failure_detail_names_each_symbol_and_error() -> None:
    report = summarize_coverage(
        ["OGDC", "MCB"],
        {"OGDC": "QuoteSourceError: parse_failure", "MCB": "TimeoutError: timed out"},
    )

    detail = report.failure_detail()
    assert "OGDC: QuoteSourceError: parse_failure" in detail
    assert "MCB: TimeoutError: timed out" in detail


def test_price_drift_uses_the_larger_of_absolute_and_relative_tolerance() -> None:
    report = compare_prices(
        {"OGDC": 320.0, "MCB": 405.0, "LUCK": 417.58},
        {"OGDC": 308.48, "MCB": 404.79, "LUCK": 417.58},
        symbols=["OGDC", "MCB", "LUCK"],
    )

    by_symbol = {finding.symbol: finding for finding in report.comparisons}
    assert not by_symbol["OGDC"].within_tolerance
    assert by_symbol["OGDC"].tolerance == pytest.approx(3.0848)
    assert by_symbol["MCB"].within_tolerance
    assert by_symbol["LUCK"].within_tolerance
    assert [finding.symbol for finding in report.violations] == ["OGDC"]
    assert "OGDC" in report.violation_detail()
    assert "1/3" in report.summary()


def test_price_drift_treats_the_tolerance_boundary_as_within() -> None:
    report = compare_prices(
        {"OGDC": 309.48},
        {"OGDC": 308.48},
        symbols=["OGDC"],
    )

    assert report.comparisons[0].absolute_difference == pytest.approx(1.0)
    assert report.comparisons[0].within_tolerance


def test_price_drift_reports_symbols_missing_from_either_source() -> None:
    report = compare_prices(
        {"OGDC": 308.48, "MCB": 404.79},
        {"OGDC": 308.48},
        symbols=["OGDC", "MCB"],
    )

    assert report.missing == ("MCB",)
    assert report.violations == ()
    assert "missing" in report.summary()


def test_price_drift_rejects_invalid_prices() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        compare_prices({"OGDC": -1.0}, {"OGDC": 1.0}, symbols=["OGDC"])

    with pytest.raises(ValueError, match="finite"):
        compare_prices({"OGDC": float("nan")}, {"OGDC": 1.0}, symbols=["OGDC"])


def sector_performance(
    *,
    sector: str = "OIL & GAS EXPLORATION COMPANIES",
    weighted_change_percent: float = 1.25,
    contribution_points: float = 42.5,
    index_value: float | None = None,
) -> SectorPerformance:
    return SectorPerformance(
        sector=sector,
        constituent_count=3,
        advancers=2,
        decliners=1,
        unchanged=0,
        weighted_change_percent=weighted_change_percent,
        weighting_method="index_weight",
        contribution_points=contribution_points,
        total_volume=1_000_000,
        index_value=index_value,
        index_level_note="PSX does not publish a per-sector index level.",
        calculation_note="Derived from KSE-100 rows.",
        top_gainers=[],
        top_losers=[],
    )


def test_sector_sanity_accepts_a_plausible_sector() -> None:
    findings = check_sector_sanity([sector_performance()])

    assert findings == ()


def test_sector_sanity_flags_a_fabricated_index_level() -> None:
    findings = check_sector_sanity([sector_performance(index_value=12345.0)])

    assert len(findings) == 1
    assert findings[0].scope == "OIL & GAS EXPLORATION COMPANIES"
    assert "index_value" in findings[0].detail
    assert "fabricated" in findings[0].describe()


def test_sector_sanity_flags_change_and_contribution_outside_bounds() -> None:
    findings = check_sector_sanity(
        [sector_performance(weighted_change_percent=25.0, contribution_points=9_000.0)]
    )

    checks = {finding.check for finding in findings}
    assert checks == {"weighted_change_percent", "contribution_points"}
    assert all(finding.scope == "OIL & GAS EXPLORATION COMPANIES" for finding in findings)


def constituent(symbol: str, *, price: float = 100.0, weight: float = 1.0) -> KSE100Constituent:
    return KSE100Constituent(
        symbol=symbol,
        name=f"{symbol} Limited",
        previous_close=price,
        price=price,
        change=0.0,
        change_percent=0.0,
        index_weight_percent=weight,
        index_points=0.0,
        volume=1_000,
    )


def test_kse100_sanity_accepts_a_full_weighted_snapshot() -> None:
    snapshot = KSE100Snapshot(constituents=[constituent(f"S{index:02d}") for index in range(100)])

    assert check_kse100_snapshot(snapshot) == ()


def test_kse100_sanity_flags_size_weight_and_price_problems() -> None:
    snapshot = KSE100Snapshot(
        constituents=[constituent("OGDC", price=0.0, weight=50.0), constituent("MCB")]
    )

    findings = check_kse100_snapshot(snapshot)
    checks = {finding.check for finding in findings}
    assert checks == {"constituent_count", "index_weight_sum", "price"}
