"""Score a model's tool call against one expected prompt.

The three required failure classes are kept independent: a call can use the
wrong tool, omit an expected argument, and pass a different value for another
argument at the same time, and each is reported separately. ``model_error``
covers a request that produced no call at all, and ``unexpected_arg`` covers
arguments the ground truth did not ask for.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal

from psx_mcp.evals.prompts import EvalPrompt
from psx_mcp.sectors import normalize_sector


class FailureKind(StrEnum):
    """Why a tool call did not match ground truth."""

    WRONG_TOOL = "wrong_tool"
    MISSING_ARG = "missing_arg"
    MISMATCHED_VALUE = "mismatched_value"
    UNEXPECTED_ARG = "unexpected_arg"
    MODEL_ERROR = "model_error"


@dataclass(frozen=True)
class ToolCall:
    """A tool call returned by the model."""

    name: str
    args: dict[str, Any]


@dataclass(frozen=True)
class Finding:
    """One reason a call failed."""

    kind: FailureKind
    message: str
    argument: str | None = None


@dataclass(frozen=True)
class Score:
    """The outcome of comparing one expected prompt with the model's calls."""

    status: Literal["passed", "failed"]
    findings: tuple[Finding, ...]
    call: ToolCall | None

    @property
    def passed(self) -> bool:
        return self.status == "passed"

    @property
    def failure_kinds(self) -> tuple[FailureKind, ...]:
        return tuple(finding.kind for finding in self.findings)

    @property
    def messages(self) -> tuple[str, ...]:
        return tuple(finding.message for finding in self.findings)


def score_calls(prompt: EvalPrompt, calls: Sequence[ToolCall]) -> Score:
    """Score the model's calls, using the call that best matches ground truth."""
    if not calls:
        return Score(
            status="failed",
            findings=(
                Finding(
                    kind=FailureKind.MODEL_ERROR,
                    message="The model returned no tool call.",
                ),
            ),
            call=None,
        )

    scored = [_score_one(prompt, call) for call in calls]
    return min(scored, key=lambda score: len(score.findings))


def model_error_score(message: str) -> Score:
    """Build a failed score for an API or transport failure."""
    return Score(
        status="failed",
        findings=(Finding(kind=FailureKind.MODEL_ERROR, message=message),),
        call=None,
    )


def _score_one(prompt: EvalPrompt, call: ToolCall) -> Score:
    findings: list[Finding] = []

    if call.name != prompt.expected_tool:
        findings.append(
            Finding(
                kind=FailureKind.WRONG_TOOL,
                message=f"Expected tool {prompt.expected_tool!r}, model called {call.name!r}.",
            )
        )

    for argument, expected in prompt.expected_args.items():
        if argument not in call.args:
            findings.append(
                Finding(
                    kind=FailureKind.MISSING_ARG,
                    message=f"Missing expected argument {argument!r}.",
                    argument=argument,
                )
            )
        elif not _values_match(expected, call.args[argument], argument=argument):
            findings.append(
                Finding(
                    kind=FailureKind.MISMATCHED_VALUE,
                    message=(
                        f"Argument {argument!r} expected {expected!r}, got {call.args[argument]!r}."
                    ),
                    argument=argument,
                )
            )

    allowed = set(prompt.expected_args) | set(prompt.allow_extra_args)
    for argument in call.args:
        if argument not in allowed:
            findings.append(
                Finding(
                    kind=FailureKind.UNEXPECTED_ARG,
                    message=f"Unexpected argument {argument!r}.",
                    argument=argument,
                )
            )

    status: Literal["passed", "failed"] = "passed" if not findings else "failed"
    return Score(status=status, findings=tuple(findings), call=call)


def _values_match(expected: Any, actual: Any, *, argument: str) -> bool:
    if _is_number(expected) and _is_number(actual):
        return bool(expected == actual)
    if isinstance(expected, str) and isinstance(actual, str):
        return _normalize_string(expected, argument) == _normalize_string(actual, argument)
    return bool(expected == actual)


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _normalize_string(value: str, argument: str) -> str:
    if argument == "sector":
        return normalize_sector(value)
    return " ".join(value.split()).casefold()
