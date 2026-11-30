"""Unit tests for pytest-plugin helpers."""

import pytest

from psx_mcp.harness.pytest_plugin import detect_mode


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
