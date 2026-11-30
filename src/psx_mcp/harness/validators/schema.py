"""Payload schema validators for tool envelopes.

These validators read the serialized ``structured_content`` dict returned by
the MCP client, not the domain models. That catches aliasing, exclusion, and
serialization drift that model-level checks would miss.
"""

import math
from collections.abc import Mapping
from typing import Any, NoReturn

from psx_mcp.errors import ErrorKind
from psx_mcp.models import MatchType

_ERROR_KINDS = frozenset(kind.value for kind in ErrorKind)
_MATCH_TYPES = frozenset(match.value for match in MatchType)


class ValidationError(AssertionError):
    """A tool payload violated a reliability invariant."""


def fail(message: str) -> NoReturn:
    """Raise :class:`ValidationError` with a precise message."""
    raise ValidationError(message)


def as_mapping(value: Any, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        fail(f"{label} must be an object, got {type(value).__name__}")
    return value


def as_list(value: Any, label: str) -> list[Any]:
    if not isinstance(value, list):
        fail(f"{label} must be a list, got {type(value).__name__}")
    return value


def require_key(mapping: Mapping[str, Any], key: str, label: str) -> Any:
    if key not in mapping:
        fail(f"{label}.{key} is required")
    return mapping[key]


def require_str(
    mapping: Mapping[str, Any],
    key: str,
    label: str,
    *,
    allow_empty: bool = False,
) -> str:
    value = require_key(mapping, key, label)
    if not isinstance(value, str):
        fail(f"{label}.{key} must be a string, got {type(value).__name__}")
    if not allow_empty and not value.strip():
        fail(f"{label}.{key} must not be empty")
    return value


def require_optional_str(mapping: Mapping[str, Any], key: str, label: str) -> str | None:
    value = require_key(mapping, key, label)
    if value is None:
        return None
    if not isinstance(value, str):
        fail(f"{label}.{key} must be a string or null, got {type(value).__name__}")
    return value


def require_bool(mapping: Mapping[str, Any], key: str, label: str) -> bool:
    value = require_key(mapping, key, label)
    if not isinstance(value, bool):
        fail(f"{label}.{key} must be a boolean, got {type(value).__name__}")
    return value


def require_int(mapping: Mapping[str, Any], key: str, label: str) -> int:
    value = require_key(mapping, key, label)
    if isinstance(value, bool) or not isinstance(value, int):
        fail(f"{label}.{key} must be an integer, got {type(value).__name__}")
    return value


def require_optional_int(mapping: Mapping[str, Any], key: str, label: str) -> int | None:
    value = require_key(mapping, key, label)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        fail(f"{label}.{key} must be an integer or null, got {type(value).__name__}")
    return value


def require_number(mapping: Mapping[str, Any], key: str, label: str) -> float:
    value = require_key(mapping, key, label)
    return _number(value, f"{label}.{key}")


def require_optional_number(mapping: Mapping[str, Any], key: str, label: str) -> float | None:
    value = require_key(mapping, key, label)
    if value is None:
        return None
    return _number(value, f"{label}.{key}")


def _number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        fail(f"{label} must be a finite number, got {type(value).__name__}")
    number = float(value)
    if not math.isfinite(number):
        fail(f"{label} must be a finite number, got {value!r}")
    return number


def require_success_payload(payload: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    """Return the named payload from a successful envelope."""
    if payload.get("ok") is not True:
        fail(f"expected a successful envelope before checking {key}")
    return as_mapping(require_key(payload, key, "payload"), f"payload.{key}")


def validate_envelope(
    payload: Mapping[str, Any],
    *,
    payload_key: str,
    expect_ok: bool | None = None,
    expected_error_kind: str | None = None,
) -> None:
    """Validate the shared success/error envelope and its metadata."""
    envelope = as_mapping(payload, "payload")
    ok = require_bool(envelope, "ok", "payload")
    if expect_ok is not None and ok is not expect_ok:
        fail(f"payload.ok must be {expect_ok}, got {ok}")

    meta = as_mapping(require_key(envelope, "meta", "payload"), "payload.meta")
    source = as_mapping(require_key(meta, "source", "payload.meta"), "payload.meta.source")
    require_str(source, "name", "payload.meta.source")
    require_str(source, "url", "payload.meta.source")
    require_str(meta, "fetched_at", "payload.meta")
    disclaimer = as_mapping(
        require_key(meta, "disclaimer", "payload.meta"), "payload.meta.disclaimer"
    )
    if require_bool(disclaimer, "not_investment_advice", "payload.meta.disclaimer") is not True:
        fail("payload.meta.disclaimer.not_investment_advice must be true")

    error = envelope.get("error")
    if ok:
        if error is not None:
            fail("payload.error must be null on a successful response")
        if expected_error_kind is not None:
            fail(f"expected error kind {expected_error_kind!r}, but the response succeeded")
        if envelope.get(payload_key) is None:
            fail(f"payload.{payload_key} must be non-null on a successful response")
    else:
        if envelope.get(payload_key) is not None:
            fail(f"payload.{payload_key} must be null on an error response")
        typed = as_mapping(error, "payload.error")
        kind = require_str(typed, "kind", "payload.error")
        require_str(typed, "message", "payload.error")
        if kind not in _ERROR_KINDS:
            fail(f"payload.error.kind {kind!r} is not a known error kind")
        if expected_error_kind is not None and kind != expected_error_kind:
            fail(f"payload.error.kind must be {expected_error_kind!r}, got {kind!r}")


def validate_quote_schema(payload: Mapping[str, Any]) -> None:
    quote = as_mapping(require_key(payload, "quote", "payload"), "payload.quote")
    for key in ("symbol", "name", "sector", "data_timestamp"):
        require_str(quote, key, "payload.quote")
    for key in (
        "price",
        "change",
        "change_percent",
        "open",
        "high",
        "low",
        "previous_close",
    ):
        require_number(quote, key, "payload.quote")
    require_int(quote, "volume", "payload.quote")


def validate_search_schema(payload: Mapping[str, Any]) -> None:
    require_str(payload, "query", "payload", allow_empty=True)
    require_int(payload, "count", "payload")
    rows = as_list(require_key(payload, "results", "payload"), "payload.results")
    for index, row in enumerate(rows):
        label = f"payload.results[{index}]"
        result = as_mapping(row, label)
        require_str(result, "symbol", label)
        require_str(result, "name", label)
        require_optional_str(result, "sector", label)
        match_type = require_str(result, "match_type", label)
        if match_type not in _MATCH_TYPES:
            fail(f"{label}.match_type {match_type!r} is not a known match type")
        score = require_number(result, "score", label)
        if not 0.0 <= score <= 1.0:
            fail(f"{label}.score must be between 0 and 1, got {score}")


def validate_sector_list_schema(payload: Mapping[str, Any]) -> None:
    require_int(payload, "count", "payload")
    sectors = as_list(require_key(payload, "sectors", "payload"), "payload.sectors")
    for index, sector in enumerate(sectors):
        if not isinstance(sector, str) or not sector.strip():
            fail(f"payload.sectors[{index}] must be a non-empty string")


def validate_sector_performance_schema(payload: Mapping[str, Any]) -> None:
    performance = as_mapping(require_key(payload, "performance", "payload"), "payload.performance")
    require_str(performance, "sector", "payload.performance")
    for key in ("constituent_count", "advancers", "decliners", "unchanged", "total_volume"):
        require_int(performance, key, "payload.performance")
    for key in ("weighted_change_percent", "contribution_points"):
        require_number(performance, key, "payload.performance")
    weighting = require_str(performance, "weighting_method", "payload.performance")
    if weighting not in {"index_weight", "simple_average"}:
        fail(f"payload.performance.weighting_method {weighting!r} is not supported")
    for key in ("index_value", "index_change", "index_change_percent"):
        require_optional_number(performance, key, "payload.performance")
    require_str(performance, "index_level_note", "payload.performance")
    require_str(performance, "calculation_note", "payload.performance")
    for key in ("top_gainers", "top_losers"):
        movers = as_list(require_key(performance, key, "payload.performance"), key)
        for index, row in enumerate(movers):
            label = f"payload.performance.{key}[{index}]"
            mover = as_mapping(row, label)
            require_str(mover, "symbol", label)
            require_str(mover, "name", label)
            for field in ("price", "change", "change_percent"):
                require_number(mover, field, label)


def validate_financials_schema(payload: Mapping[str, Any]) -> None:
    financials = as_mapping(require_key(payload, "financials", "payload"), "payload.financials")
    for key in ("symbol", "name", "sector", "eps_ttm_basis", "market_cap_unit"):
        require_str(financials, key, "payload.financials")
    for key in (
        "eps_ttm",
        "eps_latest_quarter",
        "eps_latest_annual",
        "pe_ratio_ttm",
        "dividend_yield",
        "last_dividend",
        "market_cap",
        "book_value_per_share",
    ):
        require_optional_number(financials, key, "payload.financials")
    for key in ("eps_latest_annual_fiscal_year", "shares_outstanding"):
        require_optional_int(financials, key, "payload.financials")
    for key in ("eps_latest_quarter_label", "market_cap_note", "data_timestamp"):
        require_optional_str(financials, key, "payload.financials")

    missing = as_list(
        require_key(financials, "missing_fields", "payload.financials"),
        "payload.financials.missing_fields",
    )
    for index, row in enumerate(missing):
        label = f"payload.financials.missing_fields[{index}]"
        entry = as_mapping(row, label)
        require_str(entry, "field", label)
        require_str(entry, "reason", label)
