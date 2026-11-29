import httpx
import pytest

ROBOTS_URL = "https://dps.psx.com.pk/robots.txt"


@pytest.fixture
def allow_robots(request: pytest.FixtureRequest) -> None:
    """Treat an absent robots.txt as allow-all (RFC 9309), matching the live portal."""
    if "respx_mock" not in request.fixturenames:
        return
    router = request.getfixturevalue("respx_mock")
    router.get(ROBOTS_URL).mock(return_value=httpx.Response(404))
