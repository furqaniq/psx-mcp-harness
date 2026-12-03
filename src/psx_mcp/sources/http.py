"""Reusable polite HTTP client: robots.txt gate, retries, and backoff.

This is the only module that decides whether a scrape is allowed and how hard
the client may retry. Source clients supply URLs and parse bodies; they do not
implement politeness themselves.

Retries apply to HTTP 429, 5xx, and transient transport errors (connect/read
timeouts and connect errors). The delay before retry ``n`` (1-based) is
``min(base * 2**(n - 1), cap) * jitter()``, where ``jitter`` returns a factor in
``[0, 1]``. Transport failures get ``max_transport_retries`` retries and are
also bounded by the total ``max_attempts`` budget.

One keep-alive :class:`httpx.AsyncClient` is reused for every request made by
an instance. Call :meth:`PoliteHttpClient.aclose` when the owner shuts down;
the MCP server does this from its lifespan.

Defaults (override with constructor args or environment variables):

- ``PSX_MCP_HTTP_MAX_ATTEMPTS`` — total attempts, 3.
- ``PSX_MCP_HTTP_MAX_TRANSPORT_RETRIES`` — transport retries, 1.
- ``PSX_MCP_HTTP_BACKOFF_BASE_SECONDS`` — 0.5.
- ``PSX_MCP_HTTP_BACKOFF_MAX_SECONDS`` — 8.0.
- ``PSX_MCP_HTTP_TIMEOUT_SECONDS`` — 20.0; the portal has been measured at
  3–17s per cold page load, so the old 10s limit was too aggressive.
- ``PSX_MCP_HTTP_TOTAL_TIMEOUT_SECONDS`` — 45.0 for one ``get`` call, including
  the robots preflight and all retries.

A missing robots.txt (HTTP 4xx) means "allow all" per RFC 9309. Only a
successful ``text/plain`` robots response is parsed; a response with no content
type is sniffed and rejected if it looks like HTML. Any other body is not
treated as rules. If robots.txt is required but remains unavailable after its
bounded retries (5xx or transport error), scraping is refused.
"""

import asyncio
import os
import random
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from psx_mcp.errors import ErrorKind, QuoteSourceError

USER_AGENT = "psx-mcp/1.0 (+https://github.com/furqaniq/psx-mcp-harness)"

MAX_ATTEMPTS_ENV = "PSX_MCP_HTTP_MAX_ATTEMPTS"
MAX_TRANSPORT_RETRIES_ENV = "PSX_MCP_HTTP_MAX_TRANSPORT_RETRIES"
BACKOFF_BASE_ENV = "PSX_MCP_HTTP_BACKOFF_BASE_SECONDS"
BACKOFF_MAX_ENV = "PSX_MCP_HTTP_BACKOFF_MAX_SECONDS"
TIMEOUT_ENV = "PSX_MCP_HTTP_TIMEOUT_SECONDS"
TOTAL_TIMEOUT_ENV = "PSX_MCP_HTTP_TOTAL_TIMEOUT_SECONDS"


@dataclass(frozen=True)
class HttpPolicy:
    """Retry, backoff, and timeout policy for polite scraping."""

    max_attempts: int = 3
    max_transport_retries: int = 1
    backoff_base_seconds: float = 0.5
    backoff_max_seconds: float = 8.0
    timeout_seconds: float = 20.0
    total_timeout_seconds: float = 45.0

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError(f"max_attempts must be at least 1, got {self.max_attempts}")
        if self.max_transport_retries < 0:
            raise ValueError("max_transport_retries must not be negative")
        if self.backoff_base_seconds < 0:
            raise ValueError("backoff_base_seconds must not be negative")
        if self.backoff_max_seconds < 0:
            raise ValueError("backoff_max_seconds must not be negative")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if self.total_timeout_seconds <= 0:
            raise ValueError("total_timeout_seconds must be positive")

    @classmethod
    def from_env(cls) -> "HttpPolicy":
        """Build a policy from the environment, falling back to defaults."""
        return cls(
            max_attempts=_env_int(MAX_ATTEMPTS_ENV, 3),
            max_transport_retries=_env_int(MAX_TRANSPORT_RETRIES_ENV, 1),
            backoff_base_seconds=_env_float(BACKOFF_BASE_ENV, 0.5),
            backoff_max_seconds=_env_float(BACKOFF_MAX_ENV, 8.0),
            timeout_seconds=_env_float(TIMEOUT_ENV, 20.0),
            total_timeout_seconds=_env_float(TOTAL_TIMEOUT_ENV, 45.0),
        )

    def backoff_seconds(self, retry: int, jitter: float) -> float:
        """Delay before retry ``retry`` (1-based), capped and jittered."""
        raw = min(self.backoff_base_seconds * 2.0 ** (retry - 1), self.backoff_max_seconds)
        return raw * max(0.0, min(1.0, jitter))


class PoliteHttpClient:
    """Fetch URLs only after robots.txt permits it, retrying transient failures."""

    def __init__(
        self,
        policy: HttpPolicy | None = None,
        *,
        sleep: Callable[[float], Awaitable[None]] | None = None,
        jitter: Callable[[], float] | None = None,
        monotonic: Callable[[], float] | None = None,
        user_agent: str = USER_AGENT,
    ) -> None:
        self.policy = policy or HttpPolicy.from_env()
        self._sleep = sleep or asyncio.sleep
        self._jitter = jitter or random.random
        self._monotonic = monotonic or time.monotonic
        self._user_agent = user_agent
        self._client: httpx.AsyncClient | None = None
        self._robots_parser: RobotFileParser | None = None
        self._robots_checked = False
        self._robots_lock = asyncio.Lock()

    async def aclose(self) -> None:
        """Close the shared HTTP client; a later request lazily opens a new one."""
        client, self._client = self._client, None
        if client is not None:
            await client.aclose()

    async def get(
        self,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> httpx.Response:
        """Return a non-retryable response, or raise a typed politeness error."""
        deadline = self._monotonic() + self.policy.total_timeout_seconds
        await self._ensure_robots(url, deadline)
        if self._robots_parser is not None and not self._robots_parser.can_fetch(
            self._user_agent, url
        ):
            raise QuoteSourceError(
                ErrorKind.ROBOTS_DENIED,
                f"robots.txt disallows fetching {url} for {self._user_agent!r}.",
            )

        return await self._fetch(url, accept="text/html", headers=headers, deadline=deadline)

    async def _fetch(
        self,
        url: str,
        *,
        accept: str,
        headers: Mapping[str, str] | None = None,
        deadline: float,
    ) -> httpx.Response:
        attempt = 0
        transport_failures = 0
        while True:
            attempt += 1
            try:
                response = await self._request(
                    url, accept=accept, headers=headers, deadline=deadline
                )
            except (httpx.TransportError, TimeoutError) as exc:
                transport_failures += 1
                if (
                    attempt >= self.policy.max_attempts
                    or transport_failures > self.policy.max_transport_retries
                ):
                    raise QuoteSourceError(
                        ErrorKind.SOURCE_UNAVAILABLE,
                        (
                            f"Network error contacting the source ({type(exc).__name__}) "
                            f"after {attempt} {_attempt_word(attempt)} with exponential backoff."
                        ),
                    ) from exc
                await self._backoff(attempt)
                continue

            status = response.status_code
            if status == 429:
                if attempt >= self.policy.max_attempts:
                    raise QuoteSourceError(
                        ErrorKind.RATE_LIMITED,
                        (
                            f"Source rate-limited the request (HTTP 429) after {attempt} "
                            f"{_attempt_word(attempt)} with exponential backoff."
                        ),
                    )
                await self._backoff(attempt)
                continue

            if 500 <= status <= 599:
                if attempt >= self.policy.max_attempts:
                    raise QuoteSourceError(
                        ErrorKind.SOURCE_UNAVAILABLE,
                        (
                            f"Source returned HTTP {status} after {attempt} "
                            f"{_attempt_word(attempt)} with exponential backoff."
                        ),
                    )
                await self._backoff(attempt)
                continue

            return response

    async def _backoff(self, retry: int) -> None:
        await self._sleep(self.policy.backoff_seconds(retry, self._jitter()))

    async def _ensure_robots(self, url: str, deadline: float) -> None:
        if self._robots_checked:
            return

        async with self._robots_lock:
            if self._robots_checked:
                return

            robots_url = _robots_url(url)
            try:
                response = await self._fetch(robots_url, accept="text/plain", deadline=deadline)
            except QuoteSourceError as exc:
                raise QuoteSourceError(
                    ErrorKind.ROBOTS_DENIED,
                    (
                        f"robots.txt at {robots_url} could not be retrieved ({exc}); "
                        "refusing to scrape."
                    ),
                ) from exc

            status = response.status_code
            if 200 <= status <= 299:
                if _is_robots_text(response):
                    parser = RobotFileParser()
                    parser.parse(response.text.splitlines())
                    self._robots_parser = parser
            elif not 400 <= status <= 499:
                raise QuoteSourceError(
                    ErrorKind.ROBOTS_DENIED,
                    (f"robots.txt at {robots_url} returned HTTP {status}; refusing to scrape."),
                )

            self._robots_checked = True

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=self.policy.timeout_seconds,
                follow_redirects=True,
            )
        return self._client

    async def _request(
        self,
        url: str,
        *,
        accept: str,
        headers: Mapping[str, str] | None = None,
        deadline: float,
    ) -> httpx.Response:
        request_headers = {"User-Agent": self._user_agent, "Accept": accept}
        if headers is not None:
            request_headers.update(headers)
        timeout = self._attempt_timeout(deadline)
        async with asyncio.timeout(timeout):
            return await self._get_client().get(url, headers=request_headers)

    def _attempt_timeout(self, deadline: float) -> float:
        remaining = deadline - self._monotonic()
        if remaining <= 0:
            raise QuoteSourceError(
                ErrorKind.SOURCE_UNAVAILABLE,
                (
                    "Source request exceeded the total time budget of "
                    f"{self.policy.total_timeout_seconds:g}s."
                ),
            )
        return min(self.policy.timeout_seconds, remaining)


def _robots_url(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}/robots.txt"


def _attempt_word(attempt: int) -> str:
    return "attempt" if attempt == 1 else "attempts"


def _is_robots_text(response: httpx.Response) -> bool:
    """Parse only plain text; a missing header is sniffed so HTML is still rejected."""
    content_type = str(response.headers.get("content-type", "")).strip().lower()
    if not content_type:
        return not _looks_like_html(response.text)
    return content_type.split(";", 1)[0].strip() == "text/plain"


def _looks_like_html(text: str) -> bool:
    start = text.lstrip().lower()
    return start.startswith("<!doctype html") or start.startswith("<html")


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number, got {raw!r}") from exc


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc
