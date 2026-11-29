from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import respx
from fastmcp import Client

from psx_mcp.cache import AsyncTTLCache
from psx_mcp.errors import ErrorKind, QuoteSourceError
from psx_mcp.server import create_server
from psx_mcp.sources.http import USER_AGENT, HttpPolicy, PoliteHttpClient
from psx_mcp.sources.psx_portal import PSXPortalSource
from psx_mcp.tools import quotes

ROBOTS_URL = "https://dps.psx.com.pk/robots.txt"
COMPANY_URL = "https://dps.psx.com.pk/company/OGDC"
HTML_FIXTURE = Path(__file__).parent.parent / "fixtures" / "psx_portal" / "company_OGDC.html"


def company_html() -> str:
    return HTML_FIXTURE.read_text(encoding="utf-8")


def mock_robots(
    respx_mock: respx.MockRouter,
    body: str | None = None,
    status: int = 200,
    content_type: str = "text/plain",
) -> respx.Route:
    if body is None:
        return respx_mock.get(ROBOTS_URL).mock(return_value=httpx.Response(404))
    return respx_mock.get(ROBOTS_URL).mock(
        return_value=httpx.Response(
            status,
            text=body,
            headers={"content-type": content_type},
        )
    )


def mock_company(respx_mock: respx.MockRouter) -> respx.Route:
    return respx_mock.get(COMPANY_URL).mock(
        return_value=httpx.Response(
            200,
            html=company_html(),
            headers={"content-type": "text/html; charset=utf-8"},
        )
    )


class Sleeper:
    def __init__(self) -> None:
        self.delays: list[float] = []

    async def __call__(self, delay: float) -> None:
        self.delays.append(delay)


class Jitter:
    def __init__(self, values: list[float]) -> None:
        self._values = iter(values)

    def __call__(self) -> float:
        return next(self._values)


class FakeClock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


class Monotonic:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def polite_source(
    sleeper: Sleeper,
    jitter: Jitter,
    policy: HttpPolicy | None = None,
) -> PSXPortalSource:
    client = PoliteHttpClient(
        policy=policy or HttpPolicy(max_attempts=3, backoff_base_seconds=0.5),
        sleep=sleeper,
        jitter=jitter,
    )
    return PSXPortalSource(http=client)


async def test_missing_robots_txt_allows_scraping_and_is_checked_once(
    respx_mock: respx.MockRouter,
) -> None:
    robots = mock_robots(respx_mock)
    company = mock_company(respx_mock)
    source = PSXPortalSource()

    first = await source.get_quote("OGDC")
    second = await source.get_quote("OGDC")

    assert first.symbol == second.symbol == "OGDC"
    assert robots.call_count == 1
    assert company.call_count == 2


async def test_robots_disallow_returns_typed_error_without_fetching_the_page(
    respx_mock: respx.MockRouter,
) -> None:
    mock_robots(respx_mock, "User-agent: *\nDisallow: /company/\n")
    company = mock_company(respx_mock)

    async with Client(create_server()) as client:
        result = await client.call_tool("get_quote", {"symbol": "OGDC"})

    assert result.structured_content is not None
    assert result.structured_content["ok"] is False
    assert result.structured_content["error"]["kind"] == "robots_denied"
    assert "robots.txt" in result.structured_content["error"]["message"]
    assert company.call_count == 0


async def test_robots_rules_are_path_specific(respx_mock: respx.MockRouter) -> None:
    mock_robots(respx_mock, "User-agent: *\nDisallow: /other/\n")
    mock_company(respx_mock)

    quote = await PSXPortalSource().get_quote("OGDC")

    assert quote.symbol == "OGDC"


async def test_an_html_robots_response_is_not_parsed_as_rules(
    respx_mock: respx.MockRouter,
) -> None:
    mock_robots(
        respx_mock,
        "<html><body>Disallow: /</body></html>",
        content_type="text/html; charset=utf-8",
    )
    mock_company(respx_mock)

    quote = await PSXPortalSource().get_quote("OGDC")

    assert quote.symbol == "OGDC"


async def test_robots_without_a_content_type_header_is_parsed(
    respx_mock: respx.MockRouter,
) -> None:
    respx_mock.get(ROBOTS_URL).mock(
        return_value=httpx.Response(200, content=b"User-agent: *\nDisallow: /company/\n")
    )
    company = mock_company(respx_mock)

    async with Client(create_server()) as client:
        result = await client.call_tool("get_quote", {"symbol": "OGDC"})

    assert result.structured_content is not None
    assert result.structured_content["error"]["kind"] == "robots_denied"
    assert company.call_count == 0


async def test_unavailable_robots_txt_refuses_to_scrape(
    respx_mock: respx.MockRouter,
) -> None:
    robots = mock_robots(respx_mock, "temporarily down", status=503)
    company = mock_company(respx_mock)
    sleeper = Sleeper()
    source = polite_source(sleeper, Jitter([0.5, 0.5]))

    async with Client(create_server(quote_source=source)) as client:
        result = await client.call_tool("get_quote", {"symbol": "OGDC"})

    assert result.structured_content is not None
    assert result.structured_content["error"]["kind"] == "robots_denied"
    assert robots.call_count == 3
    assert sleeper.delays == [0.25, 0.5]
    assert company.call_count == 0


async def test_a_transport_failure_for_robots_is_retried_before_allowing(
    respx_mock: respx.MockRouter,
) -> None:
    robots = respx_mock.get(ROBOTS_URL).mock(
        side_effect=[httpx.ConnectTimeout("handshake timed out"), httpx.Response(404)]
    )
    mock_company(respx_mock)
    sleeper = Sleeper()

    quote = await polite_source(sleeper, Jitter([0.5])).get_quote("OGDC")

    assert quote.symbol == "OGDC"
    assert robots.call_count == 2
    assert sleeper.delays == [0.25]


async def test_a_transport_failure_for_the_page_is_retried_then_succeeds(
    respx_mock: respx.MockRouter,
) -> None:
    mock_robots(respx_mock)
    company = respx_mock.get(COMPANY_URL).mock(
        side_effect=[
            httpx.ReadTimeout("page was slow"),
            httpx.Response(200, html=company_html()),
        ]
    )
    sleeper = Sleeper()

    quote = await polite_source(sleeper, Jitter([0.5])).get_quote("OGDC")

    assert quote.symbol == "OGDC"
    assert company.call_count == 2
    assert sleeper.delays == [0.25]


async def test_persistent_transport_failure_is_bounded_and_typed(
    respx_mock: respx.MockRouter,
) -> None:
    mock_robots(respx_mock)
    company = respx_mock.get(COMPANY_URL).mock(
        side_effect=[httpx.ConnectTimeout("one"), httpx.ReadTimeout("two")]
    )
    sleeper = Sleeper()

    source = polite_source(sleeper, Jitter([0.5]))
    with pytest.raises(QuoteSourceError) as raised:
        await source.get_quote("OGDC")

    assert raised.value.kind is ErrorKind.SOURCE_UNAVAILABLE
    assert "2 attempts" in str(raised.value)
    assert company.call_count == 2
    assert sleeper.delays == [0.25]


async def test_the_http_client_is_reused_and_closed(respx_mock: respx.MockRouter) -> None:
    mock_robots(respx_mock)
    mock_company(respx_mock)
    http = PoliteHttpClient(policy=HttpPolicy(), sleep=Sleeper(), jitter=Jitter([]))

    assert http._client is None
    await http.get(COMPANY_URL)
    client = http._client
    assert client is not None
    await http.get(COMPANY_URL)
    assert http._client is client

    await http.aclose()
    assert http._client is None
    assert client.is_closed

    await http.get(COMPANY_URL)
    assert http._client is not None and http._client is not client
    await http.aclose()


def test_attempt_timeout_shrinks_with_the_remaining_total_budget() -> None:
    clock = Monotonic()
    http = PoliteHttpClient(
        policy=HttpPolicy(timeout_seconds=20.0, total_timeout_seconds=45.0),
        monotonic=clock,
    )
    deadline = 45.0

    assert http._attempt_timeout(deadline) == 20.0
    clock.advance(40)
    assert http._attempt_timeout(deadline) == pytest.approx(5.0)
    clock.advance(10)
    with pytest.raises(QuoteSourceError):
        http._attempt_timeout(deadline)


async def test_server_lifespan_closes_the_source_http_client(
    respx_mock: respx.MockRouter,
) -> None:
    mock_robots(respx_mock)
    mock_company(respx_mock)
    http = PoliteHttpClient(policy=HttpPolicy(), sleep=Sleeper(), jitter=Jitter([]))
    server = create_server(quote_source=PSXPortalSource(http=http))

    async with Client(server) as client:
        await client.call_tool("get_quote", {"symbol": "OGDC"})
        assert http._client is not None

    assert http._client is None


async def test_429_backs_off_exponentially_with_jitter_then_recovers(
    respx_mock: respx.MockRouter,
) -> None:
    mock_robots(respx_mock)
    company = respx_mock.get(COMPANY_URL).mock(
        side_effect=[
            httpx.Response(429),
            httpx.Response(429),
            httpx.Response(200, html=company_html()),
        ]
    )
    sleeper = Sleeper()
    source = polite_source(sleeper, Jitter([0.5, 0.5]))

    quote = await source.get_quote("OGDC")

    assert quote.symbol == "OGDC"
    assert sleeper.delays == [0.25, 0.5]
    assert company.call_count == 3


async def test_5xx_backs_off_then_recovers(respx_mock: respx.MockRouter) -> None:
    mock_robots(respx_mock)
    company = respx_mock.get(COMPANY_URL).mock(
        side_effect=[httpx.Response(503), httpx.Response(200, html=company_html())]
    )
    sleeper = Sleeper()
    source = polite_source(sleeper, Jitter([0.25]))

    quote = await source.get_quote("OGDC")

    assert quote.symbol == "OGDC"
    assert sleeper.delays == [0.125]
    assert company.call_count == 2


async def test_persistent_429_returns_rate_limited_after_retries(
    respx_mock: respx.MockRouter,
) -> None:
    mock_robots(respx_mock)
    company = respx_mock.get(COMPANY_URL).mock(return_value=httpx.Response(429))
    sleeper = Sleeper()

    async with Client(
        create_server(quote_source=polite_source(sleeper, Jitter([0.5, 0.5])))
    ) as client:
        result = await client.call_tool("get_quote", {"symbol": "OGDC"})

    assert result.structured_content is not None
    assert result.structured_content["error"]["kind"] == "rate_limited"
    assert "3 attempts" in result.structured_content["error"]["message"]
    assert sleeper.delays == [0.25, 0.5]
    assert company.call_count == 3


async def test_persistent_5xx_returns_source_unavailable_after_retries(
    respx_mock: respx.MockRouter,
) -> None:
    mock_robots(respx_mock)
    company = respx_mock.get(COMPANY_URL).mock(return_value=httpx.Response(502))
    sleeper = Sleeper()

    async with Client(
        create_server(quote_source=polite_source(sleeper, Jitter([0.5, 0.5])))
    ) as client:
        result = await client.call_tool("get_quote", {"symbol": "OGDC"})

    assert result.structured_content is not None
    assert result.structured_content["error"]["kind"] == "source_unavailable"
    assert "3 attempts" in result.structured_content["error"]["message"]
    assert company.call_count == 3


async def test_rate_limited_after_retries_serves_the_stale_cached_quote(
    respx_mock: respx.MockRouter,
) -> None:
    mock_robots(respx_mock)
    company = respx_mock.get(COMPANY_URL).mock(
        side_effect=[
            httpx.Response(200, html=company_html()),
            httpx.Response(429),
            httpx.Response(429),
            httpx.Response(429),
        ]
    )
    clock = FakeClock(datetime(2026, 11, 27, 11, 54, tzinfo=UTC))
    sleeper = Sleeper()
    source = polite_source(sleeper, Jitter([0.5, 0.5]))
    cache = AsyncTTLCache(clock=clock)

    first = await quotes.get_quote(source, "OGDC", requested_at=clock(), cache=cache)
    clock.advance(600)
    stale = await quotes.get_quote(source, "OGDC", requested_at=clock(), cache=cache)

    assert first.ok and first.meta.cache is not None
    assert first.meta.cache.status.value == "miss"
    assert stale.ok and stale.quote is not None
    assert stale.meta.cache is not None
    assert stale.meta.cache.status.value == "stale"
    assert stale.meta.is_stale is True
    assert "source outage" in (stale.meta.freshness_note or "").lower()
    assert sleeper.delays == [0.25, 0.5]
    assert company.call_count == 4


async def test_backoff_delay_is_capped(respx_mock: respx.MockRouter) -> None:
    mock_robots(respx_mock)
    company = respx_mock.get(COMPANY_URL).mock(return_value=httpx.Response(503))
    sleeper = Sleeper()
    policy = HttpPolicy(
        max_attempts=4,
        backoff_base_seconds=0.5,
        backoff_max_seconds=1.0,
    )

    source = polite_source(sleeper, Jitter([0.5, 0.5, 0.5]), policy=policy)
    with pytest.raises(QuoteSourceError) as raised:
        await source.get_quote("OGDC")

    assert raised.value.kind is ErrorKind.SOURCE_UNAVAILABLE
    assert sleeper.delays == [0.25, 0.5, 0.5]
    assert company.call_count == 4


async def test_404_is_not_retried(respx_mock: respx.MockRouter) -> None:
    mock_robots(respx_mock)
    company = respx_mock.get(COMPANY_URL).mock(return_value=httpx.Response(404))
    sleeper = Sleeper()

    source = polite_source(sleeper, Jitter([]))
    with pytest.raises(QuoteSourceError) as raised:
        await source.get_quote("OGDC")

    assert raised.value.kind is ErrorKind.UNKNOWN_SYMBOL
    assert sleeper.delays == []
    assert company.call_count == 1


async def test_user_agent_is_sent_on_scrapes(respx_mock: respx.MockRouter) -> None:
    mock_robots(respx_mock)
    seen: list[str] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["user-agent"])
        return httpx.Response(200, html=company_html())

    respx_mock.get(COMPANY_URL).mock(side_effect=record)

    await PSXPortalSource().get_quote("OGDC")

    assert seen == [USER_AGENT]


def test_http_policy_defaults_and_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "PSX_MCP_HTTP_MAX_ATTEMPTS",
        "PSX_MCP_HTTP_MAX_TRANSPORT_RETRIES",
        "PSX_MCP_HTTP_BACKOFF_BASE_SECONDS",
        "PSX_MCP_HTTP_BACKOFF_MAX_SECONDS",
        "PSX_MCP_HTTP_TIMEOUT_SECONDS",
        "PSX_MCP_HTTP_TOTAL_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(name, raising=False)

    defaults = HttpPolicy.from_env()
    assert defaults.max_attempts == 3
    assert defaults.max_transport_retries == 1
    assert defaults.backoff_base_seconds == 0.5
    assert defaults.backoff_max_seconds == 8.0
    assert defaults.timeout_seconds == 20.0
    assert defaults.total_timeout_seconds == 45.0

    monkeypatch.setenv("PSX_MCP_HTTP_MAX_ATTEMPTS", "5")
    monkeypatch.setenv("PSX_MCP_HTTP_MAX_TRANSPORT_RETRIES", "2")
    monkeypatch.setenv("PSX_MCP_HTTP_BACKOFF_BASE_SECONDS", "1.5")
    monkeypatch.setenv("PSX_MCP_HTTP_BACKOFF_MAX_SECONDS", "20")
    monkeypatch.setenv("PSX_MCP_HTTP_TIMEOUT_SECONDS", "30")
    monkeypatch.setenv("PSX_MCP_HTTP_TOTAL_TIMEOUT_SECONDS", "60")
    overridden = HttpPolicy.from_env()
    assert overridden.max_attempts == 5
    assert overridden.max_transport_retries == 2
    assert overridden.backoff_base_seconds == 1.5
    assert overridden.backoff_max_seconds == 20.0
    assert overridden.timeout_seconds == 30.0
    assert overridden.total_timeout_seconds == 60.0


def test_http_policy_rejects_invalid_values(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PSX_MCP_HTTP_MAX_ATTEMPTS", "0")
    with pytest.raises(ValueError):
        HttpPolicy.from_env()

    monkeypatch.setenv("PSX_MCP_HTTP_MAX_ATTEMPTS", "3")
    monkeypatch.setenv("PSX_MCP_HTTP_MAX_TRANSPORT_RETRIES", "-1")
    with pytest.raises(ValueError):
        HttpPolicy.from_env()

    monkeypatch.setenv("PSX_MCP_HTTP_MAX_TRANSPORT_RETRIES", "1")
    monkeypatch.setenv("PSX_MCP_HTTP_BACKOFF_BASE_SECONDS", "-1")
    with pytest.raises(ValueError):
        HttpPolicy.from_env()

    monkeypatch.setenv("PSX_MCP_HTTP_BACKOFF_BASE_SECONDS", "0.5")
    monkeypatch.setenv("PSX_MCP_HTTP_TOTAL_TIMEOUT_SECONDS", "0")
    with pytest.raises(ValueError):
        HttpPolicy.from_env()
