"""Cross-field invariants for tool payloads."""

from collections.abc import Collection, Mapping
from typing import Any

from psx_mcp.harness.validators.schema import (
    as_list,
    as_mapping,
    fail,
    require_key,
    require_number,
    require_optional_number,
    require_str,
    require_success_payload,
)
from psx_mcp.sectors import canonical_sector, load_taxonomy

CHANGE_TOLERANCE = 0.02
PERCENT_CHANGE_TOLERANCE = 0.05
MAX_MOVERS = 3
_NULLABLE_FINANCIAL_FIELDS = (
    "eps_ttm",
    "eps_latest_quarter",
    "eps_latest_annual",
    "pe_ratio_ttm",
    "dividend_yield",
    "last_dividend",
    "market_cap",
    "shares_outstanding",
    "book_value_per_share",
    "data_timestamp",
)


def validate_quote_consistency(
    payload: Mapping[str, Any],
    *,
    expected_symbol: str | None = None,
) -> None:
    quote = require_success_payload(payload, "quote")
    symbol = require_str(quote, "symbol", "quote")
    if symbol != symbol.strip().upper():
        fail(f"quote.symbol must be uppercase and unpadded, got {symbol!r}")
    if expected_symbol is not None and symbol != expected_symbol.strip().upper():
        fail(f"quote.symbol must match the request {expected_symbol!r}, got {symbol!r}")

    price = require_number(quote, "price", "quote")
    previous_close = require_number(quote, "previous_close", "quote")
    change = require_number(quote, "change", "quote")
    change_percent = require_number(quote, "change_percent", "quote")

    if abs(change - (price - previous_close)) > CHANGE_TOLERANCE:
        fail(
            "quote.change must equal price - previous_close within "
            f"{CHANGE_TOLERANCE}: change={change}, price - previous_close="
            f"{price - previous_close}"
        )

    expected_percent = change / previous_close * 100.0
    if abs(change_percent - expected_percent) > PERCENT_CHANGE_TOLERANCE:
        fail(
            "quote.change_percent must equal change / previous_close * 100 within "
            f"{PERCENT_CHANGE_TOLERANCE}: change_percent={change_percent}, "
            f"expected={expected_percent}"
        )
    require_str(quote, "data_timestamp", "quote")


def validate_search_consistency(
    payload: Mapping[str, Any],
    *,
    expected_query: str | None = None,
) -> None:
    rows = as_list(require_key(payload, "results", "payload"), "payload.results")
    count = payload.get("count")
    if count != len(rows):
        fail(f"payload.count must equal len(payload.results) ({len(rows)}), got {count!r}")

    for index, row in enumerate(rows):
        label = f"payload.results[{index}]"
        result = as_mapping(row, label)
        symbol = require_str(result, "symbol", label)
        if symbol != symbol.strip().upper():
            fail(f"{label}.symbol must be uppercase and unpadded, got {symbol!r}")
        sector = result.get("sector")
        if not isinstance(sector, str) or canonical_sector(sector) is None:
            fail(f"{label}.sector {sector!r} is not a canonical sector name")

    exact = [
        as_mapping(row, f"payload.results[{index}]").get("match_type") == "exact_ticker"
        for index, row in enumerate(rows)
    ]
    if any(exact) and (not rows or exact[0] is False):
        fail("search results with an exact ticker match must rank it first")

    if expected_query is not None:
        wanted = expected_query.strip().upper()
        if (
            wanted
            and any(_result_symbol(row) == wanted for row in rows)
            and _result_symbol(rows[0]) != wanted
        ):
            fail(f"search results must rank the exact ticker {wanted!r} first")


def validate_sector_list_consistency(payload: Mapping[str, Any]) -> None:
    sectors = as_list(require_key(payload, "sectors", "payload"), "payload.sectors")
    taxonomy = load_taxonomy()
    if len(sectors) != taxonomy.sector_count or len(sectors) != 36:
        fail(
            f"payload.sectors must contain exactly {taxonomy.sector_count} (36) canonical "
            f"sectors, got {len(sectors)}"
        )
    if len(set(sectors)) != len(sectors):
        fail("payload.sectors must not contain duplicate names")
    if sectors != sorted(sectors):
        fail("payload.sectors must be sorted")
    if payload.get("count") != len(sectors):
        fail(f"payload.count must equal len(payload.sectors) ({len(sectors)})")
    if sectors != taxonomy.sectors:
        fail("payload.sectors must match the committed canonical taxonomy")


def validate_sector_consistency(
    payload: Mapping[str, Any],
    *,
    sector: str | None = None,
    constituent_symbols: Collection[str] | None = None,
) -> None:
    performance = require_success_payload(payload, "performance")
    actual_sector = require_str(performance, "sector", "performance")
    canonical_actual = canonical_sector(actual_sector)
    if canonical_actual is None:
        fail(f"performance.sector {actual_sector!r} is not a canonical sector name")
    if sector is not None and canonical_actual != canonical_sector(sector):
        fail(f"performance.sector must match the request {sector!r}, got {actual_sector!r}")

    constituent_count = _int_field(performance, "constituent_count")
    advancers = _int_field(performance, "advancers")
    decliners = _int_field(performance, "decliners")
    unchanged = _int_field(performance, "unchanged")
    if advancers + decliners + unchanged != constituent_count:
        fail(
            "performance advancers + decliners + unchanged must sum to constituent_count: "
            f"{advancers} + {decliners} + {unchanged} != {constituent_count}"
        )

    symbols: set[str] | None = None
    if constituent_symbols is not None:
        symbols = {symbol.strip().upper() for symbol in constituent_symbols}
        if len(symbols) != constituent_count:
            fail(
                "the sector's constituents must match constituent_count: "
                f"{len(symbols)} symbols for {constituent_count} constituents"
            )

    gainers = _movers(performance, "top_gainers")
    losers = _movers(performance, "top_losers")
    if len(gainers) > MAX_MOVERS:
        fail(f"performance.top_gainers must contain at most {MAX_MOVERS} movers")
    if len(losers) > MAX_MOVERS:
        fail(f"performance.top_losers must contain at most {MAX_MOVERS} movers")

    if symbols is not None:
        stray = {mover[0] for mover in [*gainers, *losers]} - symbols
        if stray:
            fail(f"top movers must be drawn from the sector's constituents, found {sorted(stray)}")

    _assert_sorted(gainers, descending=True, label="top_gainers")
    _assert_sorted(losers, descending=False, label="top_losers")
    if any(change_percent <= 0 for _, change_percent in gainers):
        fail("performance.top_gainers must contain only positive change_percent values")
    if any(change_percent >= 0 for _, change_percent in losers):
        fail("performance.top_losers must contain only negative change_percent values")

    for key in ("index_value", "index_change", "index_change_percent"):
        if require_optional_number(performance, key, "performance") is not None:
            fail(f"performance.{key} must be null because PSX publishes no sector index level")
    note = require_str(performance, "index_level_note", "performance")
    if not note.strip():
        fail("performance.index_level_note must explain the null index fields")


def validate_financials_consistency(payload: Mapping[str, Any]) -> None:
    financials = require_success_payload(payload, "financials")
    basis = require_str(financials, "eps_ttm_basis", "financials")
    if require_optional_number(financials, "eps_ttm", "financials") is None and not basis.strip():
        fail("financials.eps_ttm_basis must explain a null eps_ttm")

    missing_rows = as_list(
        require_key(financials, "missing_fields", "financials"),
        "financials.missing_fields",
    )
    missing: dict[str, str] = {}
    for index, row in enumerate(missing_rows):
        label = f"financials.missing_fields[{index}]"
        entry = as_mapping(row, label)
        field = require_str(entry, "field", label)
        reason = require_str(entry, "reason", label)
        if field in missing:
            fail(f"{label}.field {field!r} is duplicated")
        missing[field] = reason

    for field in _NULLABLE_FINANCIAL_FIELDS:
        if financials.get(field) is not None:
            continue
        if field == "eps_ttm":
            continue
        if field not in missing:
            fail(
                f"financials.{field} is null but has no matching reason in "
                "financials.missing_fields"
            )


def _int_field(mapping: Mapping[str, Any], key: str) -> int:
    value = mapping.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        fail(f"performance.{key} must be an integer, got {type(value).__name__}")
    return value


def _movers(mapping: Mapping[str, Any], key: str) -> list[tuple[str, float]]:
    rows = as_list(require_key(mapping, key, "performance"), f"performance.{key}")
    movers: list[tuple[str, float]] = []
    for index, row in enumerate(rows):
        label = f"performance.{key}[{index}]"
        mover = as_mapping(row, label)
        symbol = require_str(mover, "symbol", label)
        change_percent = require_number(mover, "change_percent", label)
        movers.append((symbol, change_percent))
    return movers


def _assert_sorted(
    movers: list[tuple[str, float]],
    *,
    descending: bool,
    label: str,
) -> None:
    values = [change_percent for _, change_percent in movers]
    ordered = values == sorted(values, reverse=descending)
    if not ordered:
        direction = "descending" if descending else "ascending"
        fail(f"performance.{label} must be sorted by change_percent {direction}")


def _result_symbol(row: Any) -> str | None:
    if not isinstance(row, Mapping):
        return None
    symbol = row.get("symbol")
    return symbol if isinstance(symbol, str) else None
