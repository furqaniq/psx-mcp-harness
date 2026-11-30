import socket
from collections.abc import Iterator

import httpx
import pytest

from psx_mcp.harness import pytest_plugin

ROBOTS_URL = "https://dps.psx.com.pk/robots.txt"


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


@pytest.fixture(autouse=True)
def block_offline_network(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[None]:
    """Block real sockets for every non-live test; respx works above this layer."""
    if request.node.get_closest_marker("live") is not None:
        yield
        return

    def blocked(*args: object, **kwargs: object) -> None:
        raise AssertionError("network access is disabled in offline tests")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    yield


@pytest.fixture
def allow_robots(request: pytest.FixtureRequest) -> None:
    """Treat an absent robots.txt as allow-all (RFC 9309), matching the live portal."""
    if "respx_mock" not in request.fixturenames:
        return
    router = request.getfixturevalue("respx_mock")
    router.get(ROBOTS_URL).mock(return_value=httpx.Response(404))
