"""Unit tests for the tool-use eval scorer, independent of any live model."""

from psx_mcp.evals.prompts import EvalPrompt
from psx_mcp.evals.scoring import FailureKind, ToolCall, score_calls


def prompt(
    expected_tool: str = "get_quote",
    expected_args: dict[str, object] | None = None,
    *,
    allow_extra_args: list[str] | None = None,
) -> EvalPrompt:
    return EvalPrompt(
        id="case.test",
        prompt="A test prompt",
        expected_tool=expected_tool,  # type: ignore[arg-type]
        expected_args=expected_args if expected_args is not None else {"symbol": "OGDC"},
        description="A test case",
        allow_extra_args=allow_extra_args or [],
    )


def call(name: str = "get_quote", args: dict[str, object] | None = None) -> ToolCall:
    return ToolCall(name=name, args=args if args is not None else {"symbol": "OGDC"})


def test_matching_call_passes() -> None:
    score = score_calls(prompt(), [call()])

    assert score.passed
    assert score.status == "passed"
    assert score.failure_kinds == ()
    assert score.messages == ()
    assert score.call == call()


def test_wrong_tool_is_reported_separately() -> None:
    score = score_calls(prompt(), [call(name="get_company_financials")])

    assert not score.passed
    assert score.status == "failed"
    assert score.failure_kinds == (FailureKind.WRONG_TOOL,)
    assert "get_quote" in score.messages[0]


def test_missing_argument_is_reported_separately() -> None:
    score = score_calls(prompt(), [call(args={})])

    assert not score.passed
    assert score.failure_kinds == (FailureKind.MISSING_ARG,)
    assert "symbol" in score.messages[0]


def test_mismatched_value_is_reported_separately() -> None:
    score = score_calls(prompt(), [call(args={"symbol": "HBL"})])

    assert not score.passed
    assert score.failure_kinds == (FailureKind.MISMATCHED_VALUE,)
    assert "symbol" in score.messages[0]


def test_wrong_tool_missing_arg_and_mismatched_value_are_all_reported() -> None:
    score = score_calls(
        prompt(expected_args={"symbol": "OGDC", "period": "ttm"}),
        [call(name="search_symbol", args={"symbol": "HBL"})],
    )

    assert not score.passed
    assert set(score.failure_kinds) == {
        FailureKind.WRONG_TOOL,
        FailureKind.MISSING_ARG,
        FailureKind.MISMATCHED_VALUE,
    }


def test_string_arguments_ignore_case_and_collapse_whitespace() -> None:
    score = score_calls(
        prompt("search_symbol", {"query": "Meezan Bank"}),
        [call(name="search_symbol", args={"query": "  meezan   bank "})],
    )

    assert score.passed


def test_sector_arguments_treat_ampersand_and_and_as_equivalent() -> None:
    score = score_calls(
        prompt(
            "get_sector_performance",
            {"sector": "FOOD & PERSONAL CARE PRODUCTS"},
        ),
        [call(name="get_sector_performance", args={"sector": "food and personal care products"})],
    )

    assert score.passed


def test_list_sectors_rejects_unexpected_arguments() -> None:
    score = score_calls(
        prompt("list_sectors", {}),
        [call(name="list_sectors", args={"detail": "all"})],
    )

    assert not score.passed
    assert score.failure_kinds == (FailureKind.UNEXPECTED_ARG,)
    assert "detail" in score.messages[0]


def test_explicitly_allowed_extra_argument_passes() -> None:
    score = score_calls(
        prompt("list_sectors", {}, allow_extra_args=["detail"]),
        [call(name="list_sectors", args={"detail": "all"})],
    )

    assert score.passed


def test_numeric_arguments_compare_exactly() -> None:
    passing = score_calls(
        prompt(expected_args={"limit": 5}),
        [call(args={"limit": 5.0})],
    )
    failing = score_calls(
        prompt(expected_args={"limit": 5}),
        [call(args={"limit": 5.0000001})],
    )
    stringly = score_calls(
        prompt(expected_args={"limit": 5}),
        [call(args={"limit": "5"})],
    )

    assert passing.passed
    assert not failing.passed
    assert failing.failure_kinds == (FailureKind.MISMATCHED_VALUE,)
    assert not stringly.passed


def test_no_call_is_a_model_error() -> None:
    score = score_calls(prompt(), [])

    assert not score.passed
    assert score.failure_kinds == (FailureKind.MODEL_ERROR,)
    assert score.call is None
    assert score.messages


def test_best_call_wins_when_the_model_returns_more_than_one() -> None:
    score = score_calls(
        prompt(),
        [call(name="search_symbol", args={"query": "OGDC"}), call()],
    )

    assert score.passed
    assert score.call == call()
