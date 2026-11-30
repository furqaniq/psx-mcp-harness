"""Sanity bounds for numeric tool payloads."""

from collections.abc import Mapping
from typing import Any

from psx_mcp.harness.validators.schema import (
    fail,
    require_number,
    require_optional_int,
    require_optional_number,
    require_success_payload,
)

MAX_SEARCH_RESULTS = 10
PE_RATIO_MAX = 500.0


def validate_quote_sanity(payload: Mapping[str, Any]) -> None:
    quote = require_success_payload(payload, "quote")
    price = require_number(quote, "price", "quote")
    previous_close = require_number(quote, "previous_close", "quote")
    high = require_number(quote, "high", "quote")
    low = require_number(quote, "low", "quote")
    open_price = require_number(quote, "open", "quote")
    volume = require_number(quote, "volume", "quote")

    if price <= 0:
        fail(f"quote.price must be > 0, got {price}")
    if previous_close <= 0:
        fail(f"quote.previous_close must be > 0, got {previous_close}")
    if low <= 0:
        fail(f"quote.low must be > 0, got {low}")
    if high < low:
        fail(f"quote.high ({high}) must be >= quote.low ({low})")
    if open_price < 0:
        fail(f"quote.open must be >= 0, got {open_price}")
    if volume < 0:
        fail(f"quote.volume must be >= 0, got {volume}")


def validate_search_sanity(payload: Mapping[str, Any]) -> None:
    rows = payload.get("results")
    if not isinstance(rows, list):
        fail("payload.results must be a list")
    if len(rows) > MAX_SEARCH_RESULTS:
        fail(f"search results must contain at most {MAX_SEARCH_RESULTS} rows, got {len(rows)}")


def validate_sector_performance_sanity(payload: Mapping[str, Any]) -> None:
    performance = require_success_payload(payload, "performance")
    constituent_count = require_number(performance, "constituent_count", "performance")
    if constituent_count < 1:
        fail(f"performance.constituent_count must be >= 1, got {constituent_count}")
    for key in ("advancers", "decliners", "unchanged", "total_volume"):
        value = require_number(performance, key, "performance")
        if value < 0:
            fail(f"performance.{key} must be >= 0, got {value}")

    weighted = require_number(performance, "weighted_change_percent", "performance")
    if not -100.0 <= weighted <= 100.0:
        fail(f"performance.weighted_change_percent must be within [-100, 100], got {weighted}")
    require_number(performance, "contribution_points", "performance")


def validate_financials_sanity(payload: Mapping[str, Any]) -> None:
    financials = require_success_payload(payload, "financials")
    for key in (
        "eps_ttm",
        "eps_latest_quarter",
        "eps_latest_annual",
        "dividend_yield",
        "last_dividend",
        "book_value_per_share",
    ):
        require_optional_number(financials, key, "financials")

    pe_ratio = require_optional_number(financials, "pe_ratio_ttm", "financials")
    if pe_ratio is not None and not 0.0 < pe_ratio <= PE_RATIO_MAX:
        fail(
            f"financials.pe_ratio_ttm must be null or within (0, {PE_RATIO_MAX:g}], got {pe_ratio}"
        )

    market_cap = require_optional_number(financials, "market_cap", "financials")
    if market_cap is not None and market_cap <= 0:
        fail(f"financials.market_cap must be > 0 when present, got {market_cap}")

    shares = require_optional_int(financials, "shares_outstanding", "financials")
    if shares is not None and shares <= 0:
        fail(f"financials.shares_outstanding must be > 0 when present, got {shares}")
