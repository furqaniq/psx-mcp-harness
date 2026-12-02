import pytest
from fastmcp import Client
from starlette.testclient import TestClient

import psx_mcp
from psx_mcp import server

EXPECTED_TOOLS = {
    "get_company_financials",
    "get_quote",
    "get_sector_performance",
    "list_sectors",
    "search_symbol",
}

ENV_VARS = ("PSX_MCP_TRANSPORT", "PSX_MCP_HOST", "PSX_MCP_PORT", "PORT")


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)


class FakeServer:
    def __init__(self) -> None:
        self.calls: list[tuple[tuple[object, ...], dict[str, object]]] = []

    def run(self, *args: object, **kwargs: object) -> None:
        self.calls.append((args, kwargs))


def test_resolve_transport_settings_defaults_to_stdio(clean_env: None) -> None:
    settings = server.resolve_transport_settings()

    assert settings.transport == "stdio"
    assert settings.host == "0.0.0.0"
    assert settings.port == 8000


def test_resolve_transport_settings_reads_psx_port(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PSX_MCP_TRANSPORT", "http")
    monkeypatch.setenv("PSX_MCP_HOST", "127.0.0.1")
    monkeypatch.setenv("PSX_MCP_PORT", "8100")

    settings = server.resolve_transport_settings()

    assert settings.transport == "http"
    assert settings.host == "127.0.0.1"
    assert settings.port == 8100


def test_resolve_transport_settings_prefers_host_port(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PSX_MCP_TRANSPORT", "http")
    monkeypatch.setenv("PSX_MCP_PORT", "8100")
    monkeypatch.setenv("PORT", "9000")

    settings = server.resolve_transport_settings()

    assert settings.port == 9000


@pytest.mark.parametrize("transport", ["http", "streamable-http", "streamable_http", " HTTP "])
def test_resolve_transport_settings_accepts_http_aliases(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, transport: str
) -> None:
    monkeypatch.setenv("PSX_MCP_TRANSPORT", transport)

    assert server.resolve_transport_settings().transport == "http"


def test_resolve_transport_settings_rejects_unknown_transport(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PSX_MCP_TRANSPORT", "socket")

    with pytest.raises(SystemExit, match="PSX_MCP_TRANSPORT"):
        server.resolve_transport_settings()


@pytest.mark.parametrize("value", ["abc", "0", "-1", "65536", "1.5"])
def test_resolve_transport_settings_rejects_invalid_port(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("PSX_MCP_TRANSPORT", "http")
    monkeypatch.setenv("PSX_MCP_PORT", value)

    with pytest.raises(SystemExit, match="PSX_MCP_PORT"):
        server.resolve_transport_settings()


def test_resolve_transport_settings_ignores_ports_in_stdio_mode(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PORT", "not-a-port")

    settings = server.resolve_transport_settings()

    assert settings.transport == "stdio"
    assert settings.port == 8000


@pytest.mark.parametrize("value", ["", "   "])
def test_resolve_transport_settings_treats_a_blank_transport_as_stdio(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("PSX_MCP_TRANSPORT", value)

    assert server.resolve_transport_settings().transport == "stdio"


def test_main_defaults_to_stdio(clean_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeServer()
    monkeypatch.setattr(server, "create_server", lambda: fake)

    server.main()

    assert fake.calls == [((), {})]


def test_main_dispatches_http(clean_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeServer()
    monkeypatch.setattr(server, "create_server", lambda: fake)
    monkeypatch.setenv("PSX_MCP_TRANSPORT", "http")
    monkeypatch.setenv("PSX_MCP_HOST", "127.0.0.1")
    monkeypatch.setenv("PORT", "8765")

    server.main()

    assert fake.calls == [
        ((), {"transport": "http", "host": "127.0.0.1", "port": 8765, "stateless_http": True})
    ]


def test_create_http_app_exposes_health_and_ready() -> None:
    app = server.create_http_app()

    with TestClient(app) as client:
        for path in ("/health", "/ready"):
            response = client.get(path)

            assert response.status_code == 200
            assert response.headers["content-type"].startswith("application/json")
            assert response.json() == {
                "status": "ok",
                "ready": True,
                "name": "psx-mcp",
                "version": psx_mcp.__version__,
                "transport": "http",
            }


def test_create_http_app_serves_mcp_route() -> None:
    app = server.create_http_app()

    routes = [
        (getattr(route, "path", None), getattr(route, "methods", set())) for route in app.routes
    ]
    assert ("/mcp", {"DELETE", "POST"}) in routes


async def test_server_registry_keeps_five_tools() -> None:
    async with Client(server.create_server()) as client:
        tools = await client.list_tools()

    assert {tool.name for tool in tools} == EXPECTED_TOOLS
