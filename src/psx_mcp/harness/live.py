"""Pure scoring helpers for the live reliability suite.

The live tests fetch real PSX pages; this module turns those observations into
pass/fail findings. Keeping the scoring pure means the thresholds and per-case
detail are covered by the offline suite, while a live run only has to supply
real data.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from psx_mcp.models import KSE100Snapshot, SectorPerformance

DEFAULT_PRICE_DRIFT_ABSOLUTE = 0.50
DEFAULT_PRICE_DRIFT_RELATIVE = 0.01
DEFAULT_MAX_ABS_SECTOR_CHANGE_PERCENT = 15.0
DEFAULT_MAX_ABS_CONTRIBUTION_POINTS = 5_000.0
DEFAULT_KSE100_SIZE = 100
DEFAULT_INDEX_WEIGHT_SUM = 100.0
DEFAULT_INDEX_WEIGHT_TOLERANCE = 0.5


@dataclass(frozen=True)
class QuoteOutcome:
    """One quote attempt: a price or a short failure description."""

    price: float | None = None
    error: str | None = None


@dataclass(frozen=True)
class CoverageFailure:
    """One universe symbol whose quote could not be produced."""

    symbol: str
    error: str

    def describe(self) -> str:
        return f"{self.symbol}: {self.error}"


@dataclass(frozen=True)
class CoverageReport:
    """Outcome of attempting one quote per symbol in a fixed universe."""

    universe: tuple[str, ...]
    passed: tuple[str, ...]
    failures: tuple[CoverageFailure, ...]
    skipped: tuple[str, ...]

    @property
    def attempted(self) -> int:
        return len(self.passed) + len(self.failures)

    @property
    def pass_rate(self) -> float | None:
        """Passed / attempted, or ``None`` when nothing was attempted."""
        if self.attempted == 0:
            return None
        return len(self.passed) / self.attempted

    @property
    def pass_percent(self) -> float | None:
        rate = self.pass_rate
        return None if rate is None else rate * 100

    def summary(self) -> str:
        """A one-line report suitable for CI logs and assertion messages."""
        percent = self.pass_percent
        shown = "n/a" if percent is None else f"{percent:.1f}%"
        return (
            f"coverage {len(self.passed)}/{self.attempted} attempted quotes passed "
            f"({shown}), {len(self.failures)} failed, {len(self.skipped)} skipped "
            f"of {len(self.universe)} symbols"
        )

    def failure_detail(self, limit: int = 20) -> str:
        """Name each failed symbol and error, truncated to ``limit`` entries."""
        if not self.failures:
            return "no coverage failures"
        shown = [failure.describe() for failure in self.failures[:limit]]
        remainder = len(self.failures) - len(shown)
        if remainder > 0:
            shown.append(f"... and {remainder} more")
        return "; ".join(shown)


def summarize_coverage(
    universe: Sequence[str],
    outcomes: Mapping[str, str | None],
) -> CoverageReport:
    """Score one quote attempt per universe symbol.

    ``None`` means the quote parsed; a string is the failure detail (error type
    and message). Symbols absent from ``outcomes`` are reported as skipped, so
    a time-budgeted run still produces an honest report.
    """
    normalized = tuple(symbol.strip().upper() for symbol in universe)
    if any(not symbol for symbol in normalized):
        raise ValueError("coverage universe contains a blank symbol")
    if len(set(normalized)) != len(normalized):
        raise ValueError("coverage universe contains duplicate symbols")

    unknown = sorted(set(outcomes) - set(normalized))
    if unknown:
        raise ValueError(f"coverage outcomes include symbols outside the universe: {unknown}")

    passed: list[str] = []
    failures: list[CoverageFailure] = []
    skipped: list[str] = []
    for symbol in normalized:
        if symbol not in outcomes:
            skipped.append(symbol)
        elif outcomes[symbol] is None:
            passed.append(symbol)
        else:
            failures.append(CoverageFailure(symbol=symbol, error=str(outcomes[symbol])))

    return CoverageReport(
        universe=normalized,
        passed=tuple(passed),
        failures=tuple(failures),
        skipped=tuple(skipped),
    )


@dataclass(frozen=True)
class PriceDrift:
    """One primary-vs-secondary price comparison."""

    symbol: str
    primary_price: float
    secondary_price: float
    tolerance: float

    @property
    def absolute_difference(self) -> float:
        return abs(self.primary_price - self.secondary_price)

    @property
    def relative_difference(self) -> float:
        if self.secondary_price == 0:
            return 0.0 if self.absolute_difference == 0 else math.inf
        return self.absolute_difference / abs(self.secondary_price)

    @property
    def within_tolerance(self) -> bool:
        return self.absolute_difference <= self.tolerance

    def describe(self) -> str:
        return (
            f"{self.symbol}: primary {self.primary_price:.2f} vs secondary "
            f"{self.secondary_price:.2f}, difference {self.absolute_difference:.2f} "
            f"({self.relative_difference:.2%}) > tolerance {self.tolerance:.2f}"
        )


@dataclass(frozen=True)
class DriftReport:
    """Cross-source comparison for a selected symbol set."""

    comparisons: tuple[PriceDrift, ...]
    missing: tuple[str, ...]

    @property
    def violations(self) -> tuple[PriceDrift, ...]:
        return tuple(finding for finding in self.comparisons if not finding.within_tolerance)

    def summary(self) -> str:
        total = len(self.comparisons)
        return (
            f"cross-source drift {total - len(self.violations)}/{total} within tolerance, "
            f"{len(self.violations)}/{total} violations, {len(self.missing)} missing"
        )

    def violation_detail(self, limit: int = 20) -> str:
        if not self.violations:
            return "no drift violations"
        shown = [finding.describe() for finding in self.violations[:limit]]
        remainder = len(self.violations) - len(shown)
        if remainder > 0:
            shown.append(f"... and {remainder} more")
        return "; ".join(shown)


def compare_prices(
    primary: Mapping[str, float],
    secondary: Mapping[str, float],
    *,
    symbols: Sequence[str] | None = None,
    absolute_tolerance: float = DEFAULT_PRICE_DRIFT_ABSOLUTE,
    relative_tolerance: float = DEFAULT_PRICE_DRIFT_RELATIVE,
) -> DriftReport:
    """Compare primary prices against a secondary source.

    The allowed difference is ``max(absolute_tolerance, relative_tolerance *
    secondary price)``. Symbols present in only one source are reported as
    missing rather than silently skipped.
    """
    if absolute_tolerance < 0:
        raise ValueError("absolute_tolerance must be non-negative")
    if relative_tolerance < 0:
        raise ValueError("relative_tolerance must be non-negative")

    selected = (
        tuple(symbols) if symbols is not None else tuple(sorted(set(primary) & set(secondary)))
    )
    if len(set(selected)) != len(selected):
        raise ValueError("comparison symbols contain duplicates")

    missing = tuple(
        symbol for symbol in selected if symbol not in primary or symbol not in secondary
    )
    comparisons = tuple(
        _compare_one(
            symbol,
            primary[symbol],
            secondary[symbol],
            absolute_tolerance,
            relative_tolerance,
        )
        for symbol in selected
        if symbol in primary and symbol in secondary
    )
    return DriftReport(comparisons=comparisons, missing=missing)


def _compare_one(
    symbol: str,
    primary_price: float,
    secondary_price: float,
    absolute_tolerance: float,
    relative_tolerance: float,
) -> PriceDrift:
    for name, value in (("primary", primary_price), ("secondary", secondary_price)):
        if not math.isfinite(value):
            raise ValueError(f"{symbol} {name} price must be finite, got {value!r}")
        if value < 0:
            raise ValueError(f"{symbol} {name} price must be non-negative, got {value!r}")

    tolerance = max(absolute_tolerance, abs(secondary_price) * relative_tolerance)
    return PriceDrift(
        symbol=symbol,
        primary_price=primary_price,
        secondary_price=secondary_price,
        tolerance=tolerance,
    )


@dataclass(frozen=True)
class SanityFinding:
    """One failed plausibility check, named by scope and field."""

    scope: str
    check: str
    detail: str

    def describe(self) -> str:
        return f"{self.scope} [{self.check}] {self.detail}"


def check_sector_sanity(
    performances: Sequence[SectorPerformance],
    *,
    max_abs_change_percent: float = DEFAULT_MAX_ABS_SECTOR_CHANGE_PERCENT,
    max_abs_contribution_points: float = DEFAULT_MAX_ABS_CONTRIBUTION_POINTS,
) -> tuple[SanityFinding, ...]:
    """Flag implausible or fabricated sector aggregates for one trading day."""
    findings: list[SanityFinding] = []
    for performance in performances:
        fabricated = [
            name
            for name, value in (
                ("index_value", performance.index_value),
                ("index_change", performance.index_change),
                ("index_change_percent", performance.index_change_percent),
            )
            if value is not None
        ]
        if fabricated:
            findings.append(
                SanityFinding(
                    scope=performance.sector,
                    check="index_level",
                    detail=(
                        f"fabricated sector index fields: {', '.join(fabricated)}; "
                        "PSX publishes no per-sector index level"
                    ),
                )
            )

        if not math.isfinite(performance.weighted_change_percent):
            findings.append(
                SanityFinding(
                    scope=performance.sector,
                    check="weighted_change_percent",
                    detail=f"value {performance.weighted_change_percent!r} is not finite",
                )
            )
        elif abs(performance.weighted_change_percent) > max_abs_change_percent:
            findings.append(
                SanityFinding(
                    scope=performance.sector,
                    check="weighted_change_percent",
                    detail=(
                        f"{performance.weighted_change_percent:.2f}% is outside "
                        f"+/-{max_abs_change_percent:.2f}% for one day"
                    ),
                )
            )

        if not math.isfinite(performance.contribution_points):
            findings.append(
                SanityFinding(
                    scope=performance.sector,
                    check="contribution_points",
                    detail=f"value {performance.contribution_points!r} is not finite",
                )
            )
        elif abs(performance.contribution_points) > max_abs_contribution_points:
            findings.append(
                SanityFinding(
                    scope=performance.sector,
                    check="contribution_points",
                    detail=(
                        f"{performance.contribution_points:.2f} points is outside "
                        f"+/-{max_abs_contribution_points:.2f}"
                    ),
                )
            )

        counted = performance.advancers + performance.decliners + performance.unchanged
        if counted != performance.constituent_count:
            findings.append(
                SanityFinding(
                    scope=performance.sector,
                    check="constituent_counts",
                    detail=(
                        f"advancers+decliners+unchanged={counted} but "
                        f"constituent_count={performance.constituent_count}"
                    ),
                )
            )

    return tuple(findings)


def check_kse100_snapshot(
    snapshot: KSE100Snapshot,
    *,
    expected_size: int = DEFAULT_KSE100_SIZE,
    weight_sum_tolerance: float = DEFAULT_INDEX_WEIGHT_TOLERANCE,
) -> tuple[SanityFinding, ...]:
    """Flag a KSE-100 table that is incomplete or internally inconsistent."""
    findings: list[SanityFinding] = []
    count = len(snapshot.constituents)
    if count != expected_size:
        findings.append(
            SanityFinding(
                scope="KSE-100",
                check="constituent_count",
                detail=f"expected {expected_size} constituents, got {count}",
            )
        )

    weight_sum = sum(row.index_weight_percent for row in snapshot.constituents)
    if not math.isclose(weight_sum, DEFAULT_INDEX_WEIGHT_SUM, abs_tol=weight_sum_tolerance):
        findings.append(
            SanityFinding(
                scope="KSE-100",
                check="index_weight_sum",
                detail=(
                    f"weights sum to {weight_sum:.2f}%, expected "
                    f"{DEFAULT_INDEX_WEIGHT_SUM:.2f}% +/- {weight_sum_tolerance:.2f}"
                ),
            )
        )

    for row in snapshot.constituents:
        if not math.isfinite(row.price) or row.price <= 0:
            findings.append(
                SanityFinding(
                    scope=row.symbol,
                    check="price",
                    detail=f"price {row.price!r} is not a positive finite number",
                )
            )

    return tuple(findings)
