"""Unit tests for pytest-plugin helpers."""

import pytest

from psx_mcp.harness.pytest_plugin import detect_mode, marker_for_mode, resolve_results_path


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        (None, "fixture"),
        ("", "fixture"),
        ("reliability", "fixture"),
        ("not live", "fixture"),
        ("not (live)", "fixture"),
        ("live", "live"),
        ("live or reliability", "live"),
        ("(live)", "live"),
    ],
)
def test_detect_mode_uses_the_mark_expression(expression: str | None, expected: str) -> None:
    assert detect_mode(expression) == expected


@pytest.mark.parametrize(
    ("cli_value", "env_value", "expected"),
    [
        ("cli.json", "env.json", "cli.json"),
        (None, "env.json", "env.json"),
        (" ", "env.json", "env.json"),
        (None, None, None),
        ("", "", None),
    ],
)
def test_results_path_prefers_the_cli_option_then_the_environment(
    cli_value: str | None,
    env_value: str | None,
    expected: str | None,
) -> None:
    assert resolve_results_path(cli_value, env_value) == expected


def test_marker_for_mode_selects_the_harness_marker() -> None:
    assert marker_for_mode("fixture") == "reliability"
    assert marker_for_mode("live") == "live"
