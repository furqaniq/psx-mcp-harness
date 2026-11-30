"""Unit tests for the payload validators used by the reliability harness."""

from typing import Any

import pytest

from psx_mcp.harness.validators import (
    ValidationError,
    assert_coverage,
    validate_envelope,
    validate_financials_consistency,
    validate_financials_sanity,
    validate_financials_schema,
    validate_quote_consistency,
    validate_quote_sanity,
    validate_quote_schema,
    validate_search_consistency,
    validate_search_sanity,
    validate_search_schema,
    validate_sector_consistency,
    validate_sector_list_consistency,
    validate_sector_list_schema,
    validate_sector_performance_sanity,
    validate_sector_performance_schema,
)


def meta() -> dict[str, Any]:
    return {
        "source": {"name": "test source", "url": "https://example.test/data"},
        "fetched_at": "2026-11-27T11:54:00Z",
        "disclaimer": {"not_investment_advice": True, "data_may_be_delayed": True},
    }


def quote_payload(**overrides: Any) -> dict[str, Any]:
    quote: dict[str, Any] = {
        "symbol": "OGDC",
        "name": "Oil & Gas Development Company Limited",
        "sector": "OIL & GAS EXPLORATION COMPANIES",
        "price": 310.02,
        "change": -0.33,
        "change_percent": -0.11,
        "open": 310.38,
        "high": 311.55,
        "low": 309.05,
        "volume": 1_209_498,
        "previous_close": 310.35,
        "data_timestamp": "2026-11-27T16:49:00+05:00",
    }
    quote.update(overrides)
    return {"ok": True, "quote": quote, "error": None, "meta": meta()}


def error_payload(kind: str = "unknown_symbol", payload_key: str = "quote") -> dict[str, Any]:
    return {
        "ok": False,
        payload_key: None,
        "error": {"kind": kind, "message": "not found"},
        "meta": meta(),
    }


def search_payload(results: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    rows = (
        results
        if results is not None
        else [
            {
                "symbol": "OGDC",
                "name": "Oil & Gas Development Company Limited",
                "sector": "OIL & GAS EXPLORATION COMPANIES",
                "match_type": "exact_ticker",
                "score": 1.0,
            }
        ]
    )
    return {
        "ok": True,
        "query": "OGDC",
        "results": rows,
        "count": len(rows),
        "error": None,
        "meta": meta(),
    }


def sector_list_payload() -> dict[str, Any]:
    sectors = ["APPAREL", "AUTOMOBILE ASSEMBLER"]
    return {
        "ok": True,
        "sectors": sectors,
        "count": len(sectors),
        "error": None,
        "meta": meta(),
    }


def mover(symbol: str, change_percent: float) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "name": f"{symbol} Limited",
        "price": 100.0,
        "change": change_percent,
        "change_percent": change_percent,
    }


def sector_performance_payload(**overrides: Any) -> dict[str, Any]:
    performance: dict[str, Any] = {
        "sector": "COMMERCIAL BANKS",
        "constituent_count": 3,
        "advancers": 1,
        "decliners": 1,
        "unchanged": 1,
        "weighted_change_percent": 0.12,
        "weighting_method": "index_weight",
        "contribution_points": 3.5,
        "total_volume": 1_000,
        "index_value": None,
        "index_change": None,
        "index_change_percent": None,
        "index_level_note": "PSX does not publish a per-sector index level.",
        "calculation_note": "Weighted by IDX WTG.",
        "top_gainers": [mover("AAA", 1.2)],
        "top_losers": [mover("BBB", -0.8)],
    }
    performance.update(overrides)
    return {"ok": True, "performance": performance, "error": None, "meta": meta()}


def financials_payload(**overrides: Any) -> dict[str, Any]:
    financials: dict[str, Any] = {
        "symbol": "OGDC",
        "name": "Oil & Gas Development Company Limited",
        "sector": "OIL & GAS EXPLORATION COMPANIES",
        "eps_ttm": 61.04,
        "eps_ttm_basis": "Derived as FY2026 EPS minus year-ago quarter plus current quarter.",
        "eps_latest_quarter": 13.6,
        "eps_latest_quarter_label": "Q1 2027",
        "eps_latest_annual": 56.35,
        "eps_latest_annual_fiscal_year": 2026,
        "pe_ratio_ttm": 5.08,
        "dividend_yield": None,
        "last_dividend": None,
        "market_cap": 1_333_373_822_570.0,
        "market_cap_unit": "PKR",
        "market_cap_note": "Converted from thousands.",
        "shares_outstanding": 4_300_928_400,
        "book_value_per_share": None,
        "data_timestamp": "2026-11-27T16:49:00+05:00",
        "missing_fields": [
            {"field": "dividend_yield", "reason": "not published"},
            {"field": "last_dividend", "reason": "not published"},
            {"field": "book_value_per_share", "reason": "not published"},
        ],
    }
    financials.update(overrides)
    return {"ok": True, "financials": financials, "error": None, "meta": meta()}


# Envelope -----------------------------------------------------------------


def test_envelope_accepts_success_and_typed_error() -> None:
    validate_envelope(quote_payload(), payload_key="quote")
    validate_envelope(
        error_payload(),
        payload_key="quote",
        expect_ok=False,
        expected_error_kind="unknown_symbol",
    )


def test_envelope_rejects_success_with_payload_but_error() -> None:
    payload = quote_payload()
    payload["error"] = {"kind": "parse_failure", "message": "boom"}

    with pytest.raises(ValidationError, match="error"):
        validate_envelope(payload, payload_key="quote")


def test_envelope_rejects_error_with_payload() -> None:
    payload = error_payload()
    payload["quote"] = quote_payload()["quote"]

    with pytest.raises(ValidationError, match="payload"):
        validate_envelope(payload, payload_key="quote", expect_ok=False)


def test_envelope_rejects_unknown_error_kind() -> None:
    payload = error_payload(kind="made_up")

    with pytest.raises(ValidationError, match="kind"):
        validate_envelope(payload, payload_key="quote", expect_ok=False)


def test_envelope_requires_disclaimer_source_and_timestamp() -> None:
    payload = quote_payload()
    payload["meta"]["disclaimer"]["not_investment_advice"] = False

    with pytest.raises(ValidationError, match="not_investment_advice"):
        validate_envelope(payload, payload_key="quote")


def test_validation_error_is_an_assertion_error() -> None:
    assert issubclass(ValidationError, AssertionError)


# Quote --------------------------------------------------------------------


def test_quote_schema_rejects_a_missing_field() -> None:
    payload = quote_payload()
    del payload["quote"]["volume"]

    with pytest.raises(ValidationError, match="volume"):
        validate_quote_schema(payload)


def test_quote_schema_rejects_wrong_field_type() -> None:
    payload = quote_payload(volume="many")

    with pytest.raises(ValidationError, match="volume"):
        validate_quote_schema(payload)


def test_quote_sanity_rejects_non_positive_price() -> None:
    with pytest.raises(ValidationError, match="price"):
        validate_quote_sanity(quote_payload(price=0.0))


def test_quote_sanity_rejects_high_below_low() -> None:
    with pytest.raises(ValidationError, match="high"):
        validate_quote_sanity(quote_payload(high=1.0, low=2.0))


def test_quote_sanity_rejects_negative_volume() -> None:
    with pytest.raises(ValidationError, match="volume"):
        validate_quote_sanity(quote_payload(volume=-1))


def test_quote_consistency_checks_symbol_and_change_arithmetic() -> None:
    validate_quote_consistency(quote_payload(), expected_symbol="OGDC")

    with pytest.raises(ValidationError, match="symbol"):
        validate_quote_consistency(quote_payload(), expected_symbol="HBL")

    with pytest.raises(ValidationError, match="change"):
        validate_quote_consistency(quote_payload(change=-0.5))


def test_quote_consistency_checks_percent_change() -> None:
    with pytest.raises(ValidationError, match="change_percent"):
        validate_quote_consistency(quote_payload(change_percent=7.5))


# Search -------------------------------------------------------------------


def test_search_schema_rejects_more_than_ten_results() -> None:
    rows = [search_payload()["results"][0] for _ in range(11)]
    payload = search_payload(rows)

    with pytest.raises(ValidationError, match="10"):
        validate_search_sanity(payload)


def test_search_schema_and_consistency_are_valid() -> None:
    payload = search_payload()
    validate_search_schema(payload)
    validate_search_consistency(payload, expected_query="OGDC")


def test_search_consistency_requires_exact_ticker_first() -> None:
    fuzzy = {
        "symbol": "MEBL",
        "name": "Meezan Bank Limited",
        "sector": "COMMERCIAL BANKS",
        "match_type": "fuzzy",
        "score": 0.95,
    }
    exact = search_payload()["results"][0]
    payload = search_payload([fuzzy, exact])

    with pytest.raises(ValidationError, match="exact"):
        validate_search_consistency(payload)


def test_search_consistency_rejects_non_canonical_sector() -> None:
    payload = search_payload(
        [
            {
                "symbol": "OGDC",
                "name": "Oil & Gas Development Company Limited",
                "sector": "MADE UP SECTOR",
                "match_type": "exact_ticker",
                "score": 1.0,
            }
        ]
    )

    with pytest.raises(ValidationError, match="sector"):
        validate_search_consistency(payload)


# Sector taxonomy ----------------------------------------------------------


def test_sector_list_schema_and_consistency_accept_taxonomy_shape() -> None:
    payload = sector_list_payload()

    with pytest.raises(ValidationError, match="36"):
        validate_sector_list_consistency(payload)
    validate_sector_list_schema(payload)


def test_sector_list_consistency_uses_the_canonical_taxonomy() -> None:
    from psx_mcp.sectors import load_taxonomy

    taxonomy = load_taxonomy()
    payload = {
        "ok": True,
        "sectors": taxonomy.sectors,
        "count": taxonomy.sector_count,
        "error": None,
        "meta": meta(),
    }

    validate_sector_list_schema(payload)
    validate_sector_list_consistency(payload)


# Sector performance -------------------------------------------------------


def test_sector_performance_schema_and_sanity_accept_payload() -> None:
    payload = sector_performance_payload()
    validate_sector_performance_schema(payload)
    validate_sector_performance_sanity(payload)


def test_sector_sanity_rejects_out_of_range_weighted_change() -> None:
    with pytest.raises(ValidationError, match="weighted_change_percent"):
        validate_sector_performance_sanity(
            sector_performance_payload(weighted_change_percent=101.0)
        )


def test_sector_consistency_checks_counts_and_movers() -> None:
    payload = sector_performance_payload()
    validate_sector_consistency(
        payload, sector="COMMERCIAL BANKS", constituent_symbols={"AAA", "BBB", "CCC"}
    )

    with pytest.raises(ValidationError, match="sum"):
        validate_sector_consistency(sector_performance_payload(unchanged=2))


def test_sector_consistency_requires_movers_from_the_sector() -> None:
    with pytest.raises(ValidationError, match="constituent"):
        validate_sector_consistency(
            sector_performance_payload(), constituent_symbols={"AAA", "BBB"}
        )


def test_sector_consistency_requires_index_levels_to_be_null_with_a_note() -> None:
    with pytest.raises(ValidationError, match="index_value"):
        validate_sector_consistency(sector_performance_payload(index_value=42_000.0))

    with pytest.raises(ValidationError, match="index_level_note"):
        validate_sector_consistency(sector_performance_payload(index_level_note=""))


# Financials ---------------------------------------------------------------


def test_financials_schema_and_sanity_accept_payload() -> None:
    payload = financials_payload()
    validate_financials_schema(payload)
    validate_financials_sanity(payload)


def test_financials_sanity_rejects_implausible_pe() -> None:
    with pytest.raises(ValidationError, match="pe_ratio_ttm"):
        validate_financials_sanity(financials_payload(pe_ratio_ttm=501.0))

    with pytest.raises(ValidationError, match="pe_ratio_ttm"):
        validate_financials_sanity(financials_payload(pe_ratio_ttm=0.0))


def test_financials_sanity_rejects_non_positive_market_cap_and_shares() -> None:
    with pytest.raises(ValidationError, match="market_cap"):
        validate_financials_sanity(financials_payload(market_cap=0.0))

    with pytest.raises(ValidationError, match="shares_outstanding"):
        validate_financials_sanity(financials_payload(shares_outstanding=0))


def test_financials_consistency_requires_a_reason_for_every_null() -> None:
    payload = financials_payload()
    payload["financials"]["missing_fields"] = [
        entry
        for entry in payload["financials"]["missing_fields"]
        if entry["field"] != "book_value_per_share"
    ]

    with pytest.raises(ValidationError, match="book_value_per_share"):
        validate_financials_consistency(payload)


def test_financials_consistency_explains_null_eps_ttm_with_its_basis() -> None:
    payload = financials_payload(eps_ttm=None)
    payload["financials"]["missing_fields"] = [
        *payload["financials"]["missing_fields"],
        {"field": "eps_ttm", "reason": "cannot be derived"},
    ]
    validate_financials_consistency(payload)

    payload["financials"]["eps_ttm_basis"] = ""
    with pytest.raises(ValidationError, match="eps_ttm_basis"):
        validate_financials_consistency(payload)


def test_financials_consistency_requires_non_empty_missing_reasons() -> None:
    payload = financials_payload()
    payload["financials"]["missing_fields"][0]["reason"] = ""

    with pytest.raises(ValidationError, match="reason"):
        validate_financials_consistency(payload)


# Coverage -----------------------------------------------------------------


def test_coverage_returns_the_rate_and_enforces_the_minimum() -> None:
    assert assert_coverage(9, 10, 0.9) == pytest.approx(0.9)
    assert assert_coverage(100, 100, 1.0) == 1.0

    with pytest.raises(ValidationError, match="coverage"):
        assert_coverage(8, 10, 0.9)


def test_coverage_guards_the_denominator_and_bounds() -> None:
    with pytest.raises(ValidationError, match="total"):
        assert_coverage(0, 0, 1.0)

    with pytest.raises(ValidationError, match="passed"):
        assert_coverage(11, 10, 1.0)

    with pytest.raises(ValidationError, match="minimum"):
        assert_coverage(1, 1, 1.5)
