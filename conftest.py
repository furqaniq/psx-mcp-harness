"""Suite-wide pytest hooks.

Kept at the repository root so custom command-line options are registered
during pytest's initial argument parsing. Options declared in a `tests/`
conftest are loaded later and can be rejected as unrecognized on some runners.
"""

import pytest

from psx_mcp.harness import pytest_plugin


def pytest_addoption(parser: pytest.Parser) -> None:
    pytest_plugin.pytest_addoption(parser)


def pytest_configure(config: pytest.Config) -> None:
    pytest_plugin.pytest_configure(config)


def pytest_unconfigure(config: pytest.Config) -> None:
    pytest_plugin.pytest_unconfigure(config)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    pytest_plugin.pytest_collection_modifyitems(config, items)


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    pytest_plugin.pytest_runtest_logreport(report)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    pytest_plugin.pytest_sessionfinish(session, exitstatus)
