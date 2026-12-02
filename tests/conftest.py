import socket
from collections.abc import Iterator

import httpx
import pytest

ROBOTS_URL = "https://dps.psx.com.pk/robots.txt"
MAIN_SITE_ROBOTS_URL = "https://www.psx.com.pk/robots.txt"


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
    router.get(MAIN_SITE_ROBOTS_URL).mock(
        return_value=httpx.Response(
            200,
            text="User-agent: *\nDisallow: /cgi-bin/\n",
            headers={"content-type": "text/plain"},
        )
    )
