"""Offline tests for PDF filing parsing and financials enrichment.

The real 64-page OGDC quarterly report is parsed once per session; everything
else uses its bytes or its extracted text so the suite stays fast.
"""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from fastmcp import Client

from psx_mcp.cache import AsyncTTLCache, CacheConfig
from psx_mcp.errors import ErrorKind, QuoteSourceError
from psx_mcp.models import CompanyFinancials, FilingFinancials, FilingStatus, SourceRef
from psx_mcp.server import create_server
from psx_mcp.sources.company_financials import parse_company_financials
from psx_mcp.sources.http import PoliteHttpClient
from psx_mcp.sources.pdf_filing import (
    PDF_POLICY,
    PSXFilingsSource,
    extract_filing_pages,
    load_filing_registry,
    parse_filing_pages,
    parse_filing_pdf,
)
from psx_mcp.tools.financials import get_company_financials, merge_filing_financials

pytestmark = pytest.mark.usefixtures("allow_robots")
PDF_URL = "https://dps.psx.com.pk/download/document/288050.pdf"
REQUESTED_AT = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)

HTML_FIXTURE = Path(__file__).parent.parent / "fixtures" / "psx_portal" / "company_OGDC.html"
FIXTURE = (
    Path(__file__).parent.parent / "fixtures" / "psx_filings" / "OGDC-2026Q1-quarterly-report.pdf"
)
FILING_SOURCE = SourceRef(
    name="PSX filing (quarterly report)",
    url="https://dps.psx.com.pk/download/document/288050.pdf",
)


@pytest.fixture(scope="session")
def filing_bytes() -> bytes:
    return FIXTURE.read_bytes()


@pytest.fixture(scope="session")
def filing_pages(filing_bytes: bytes) -> list[str]:
    return extract_filing_pages(filing_bytes)


@pytest.fixture(scope="session")
def parsed_filing(filing_pages: list[str]):
    return parse_filing_pages(filing_pages, "OGDC", FILING_SOURCE)


def test_parser_extracts_required_equity_and_eps(parsed_filing) -> None:
    assert parsed_filing.symbol == "OGDC"
    assert parsed_filing.period_end == date(2026, 9, 30)
    assert parsed_filing.period_label == "Q1 2027"
    assert parsed_filing.eps_current_quarter == pytest.approx(13.60)
    assert parsed_filing.eps_year_ago_quarter == pytest.approx(8.91)

    components = 43_009_284 + 35_210_115 + 1_499_398_074
    assert parsed_filing.total_equity == pytest.approx(components * 1000)
    assert parsed_filing.total_equity == pytest.approx(1_577_617_473_000)


def test_dividend_uses_current_declaration_not_prior_year(parsed_filing) -> None:
    assert parsed_filing.dividend_per_share == pytest.approx(5.00)
    assert parsed_filing.dividend_per_share != pytest.approx(3.50)


def test_market_cap_is_period_end_prose_figure(parsed_filing) -> None:
    assert parsed_filing.market_cap == pytest.approx(1_362_000_000_000)
    assert parsed_filing.market_cap_as_of == date(2026, 9, 30)
    note = (parsed_filing.market_cap_note or "").lower()
    assert "prose" in note or "rounded" in note
    assert "billion" in note


def test_shares_and_book_value_are_derived_from_total_equity(parsed_filing) -> None:
    assert parsed_filing.shares_outstanding == 4_300_928_000

    expected = parsed_filing.total_equity / parsed_filing.shares_outstanding
    assert parsed_filing.book_value_per_share == pytest.approx(expected, abs=0.01)
    assert parsed_filing.book_value_per_share == pytest.approx(366.81, abs=0.01)
    note = (parsed_filing.book_value_note or "").lower()
    assert "derived" in note
    assert "average" in note
    assert "not a psx-published" in note


def company_page_financials() -> CompanyFinancials:
    return parse_company_financials(HTML_FIXTURE.read_text(encoding="utf-8"), "OGDC")


def test_merge_fills_nulls_and_preserves_page_values(parsed_filing) -> None:
    page = company_page_financials()

    merged, info = merge_filing_financials(page, parsed_filing)

    assert merged.last_dividend == pytest.approx(5.00)
    assert merged.book_value_per_share == pytest.approx(366.81, abs=0.01)

    # The company page is primary: its non-null values are never overwritten.
    assert merged.shares_outstanding == page.shares_outstanding
    assert merged.market_cap == page.market_cap
    assert merged.eps_latest_quarter == page.eps_latest_quarter
    assert merged.eps_latest_quarter_label == page.eps_latest_quarter_label

    assert set(info.fields_used) >= {"last_dividend", "book_value_per_share"}
    assert "market_cap" not in info.fields_used
    assert "shares_outstanding" not in info.fields_used

    missing = {entry.field for entry in merged.missing_fields}
    assert "last_dividend" not in missing
    assert "book_value_per_share" not in missing
    assert "dividend_yield" in missing

    assert merged.filing is info
    assert info.status is FilingStatus.PARSED
    assert info.period_label == "Q1 2027"
    assert info.period_end == date(2026, 9, 30)
    assert info.source.url == FILING_SOURCE.url
    note_text = " ".join(info.notes).lower()
    assert "market cap" in note_text
    assert "shares" in note_text
    assert "not overwritten" in note_text


def test_pe_inputs_are_present_but_pe_is_never_invented(parsed_filing) -> None:
    assert parsed_filing.eps_current_quarter == pytest.approx(13.60)
    assert parsed_filing.eps_year_ago_quarter == pytest.approx(8.91)
    note = parsed_filing.pe_inputs_note.lower()
    assert "no share price" in note
    assert "p/e = price / ttm eps" in note
    assert "pe_ratio_ttm" not in type(parsed_filing).model_fields


def test_corrupt_pdf_raises_parse_failure() -> None:
    with pytest.raises(QuoteSourceError) as excinfo:
        parse_filing_pdf(b"%PDF-1.4 garbage", "OGDC", FILING_SOURCE)

    assert excinfo.value.kind is ErrorKind.PARSE_FAILURE
    assert "no financials were fabricated" in str(excinfo.value).lower()


def test_truncated_pdf_raises_parse_failure(filing_bytes: bytes) -> None:
    with pytest.raises(QuoteSourceError) as excinfo:
        parse_filing_pdf(filing_bytes[:1_000], "OGDC", FILING_SOURCE)

    assert excinfo.value.kind is ErrorKind.PARSE_FAILURE


def test_inconsistent_equity_raises_parse_failure(filing_pages: list[str]) -> None:
    mutated = [
        page.replace(
            "Unappropriated profit 1,499,398,074 1,441,247,229",
            "Unappropriated profit 1,499,398,075 1,441,247,229",
        )
        for page in filing_pages
    ]

    with pytest.raises(QuoteSourceError) as excinfo:
        parse_filing_pages(mutated, "OGDC", FILING_SOURCE)

    assert excinfo.value.kind is ErrorKind.PARSE_FAILURE
    assert "do not sum" in str(excinfo.value)


def test_missing_required_eps_raises_parse_failure(filing_pages: list[str]) -> None:
    mutated = [
        "\n".join(line for line in page.splitlines() if not line.startswith("Earnings per share"))
        for page in filing_pages
    ]

    with pytest.raises(QuoteSourceError) as excinfo:
        parse_filing_pages(mutated, "OGDC", FILING_SOURCE)

    assert excinfo.value.kind is ErrorKind.PARSE_FAILURE
    assert "earnings per share" in str(excinfo.value).lower()


class SpyHttp:
    """An HTTP stand-in that fails the test if the network is touched."""

    def __init__(self) -> None:
        self.calls = 0

    async def get(self, url: str, *, headers: dict[str, str] | None = None):
        self.calls += 1
        raise AssertionError(f"unexpected HTTP request to {url}")

    async def aclose(self) -> None:
        return None


def test_registry_contains_the_ogdc_filing() -> None:
    entry = load_filing_registry()["OGDC"]

    assert entry.url == "https://dps.psx.com.pk/download/document/288050.pdf"
    assert "Quarterly Report" in entry.title
    assert entry.announced_on == date(2026, 10, 30)


async def test_unindexed_symbol_returns_none_without_http() -> None:
    http = SpyHttp()
    source = PSXFilingsSource(http=http)

    assert await source.get_filing_financials("NOSUCH") is None
    assert http.calls == 0
    assert "announcements" in source.source_ref("NOSUCH").url


async def test_local_dir_override_reads_symbol_pdf(tmp_path, monkeypatch) -> None:
    import psx_mcp.sources.pdf_filing as pdf_filing

    (tmp_path / "OGDC.pdf").write_bytes(b"local bytes")
    captured: dict[str, object] = {}

    def fake_parse(data: bytes, symbol: str, source: SourceRef, **kwargs):
        captured["data"] = data
        captured["symbol"] = symbol
        captured["source"] = source
        captured["kwargs"] = kwargs
        return "parsed"

    monkeypatch.setattr(pdf_filing, "parse_filing_pdf", fake_parse)
    source = PSXFilingsSource(http=SpyHttp(), local_dir=tmp_path)

    result = await source.get_filing_financials("ogdc")

    assert result == "parsed"
    assert captured["data"] == b"local bytes"
    assert captured["symbol"] == "OGDC"
    assert captured["source"] == FILING_SOURCE
    kwargs = captured["kwargs"]
    assert isinstance(kwargs, dict)
    assert "Quarterly Report" in kwargs["document_title"]
    assert kwargs["announced_on"] == date(2026, 10, 30)


def test_missing_optional_dividend_is_null_with_reason(filing_pages: list[str]) -> None:
    mutated = [
        page.replace(
            "cash dividend of Rs 5.00 per share (50%)",
            "cash dividend that is described elsewhere",
        )
        for page in filing_pages
    ]

    filing = parse_filing_pages(mutated, "OGDC", FILING_SOURCE)

    assert filing.dividend_per_share is None
    reasons = {entry.field: entry.reason for entry in filing.missing_fields}
    assert "last_dividend" in reasons
    assert reasons["last_dividend"]
    # The prior-year 3.50 must never be substituted for the missing declaration.
    assert "3.50" not in reasons["last_dividend"]


class FakeClock:
    def __init__(self, now: datetime = REQUESTED_AT) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


class StubFinancialsSource:
    def __init__(self, financials: CompanyFinancials) -> None:
        self.financials = financials
        self.calls = 0

    def source_ref(self, symbol: str) -> SourceRef:
        return SourceRef(name="Stub financials source", url=f"https://example.test/{symbol}")

    async def get_financials(self, symbol: str) -> CompanyFinancials:
        self.calls += 1
        return self.financials.model_copy(update={"symbol": symbol})


class StubFilingSource:
    def __init__(
        self,
        filing: FilingFinancials | None = None,
        failure: QuoteSourceError | None = None,
    ) -> None:
        self.filing = filing
        self.failure = failure
        self.calls = 0

    def source_ref(self, symbol: str) -> SourceRef:
        return SourceRef(name="Stub filing source", url=f"https://example.test/filings/{symbol}")

    async def get_filing_financials(self, symbol: str) -> FilingFinancials | None:
        self.calls += 1
        if self.failure is not None:
            raise self.failure
        return self.filing


async def call_tool_financials(
    *,
    clock: FakeClock,
    filing_source: Any | None = None,
    financials: CompanyFinancials | None = None,
    cache: AsyncTTLCache | None = None,
) -> dict[str, Any]:
    source = StubFinancialsSource(financials or company_page_financials())
    async with Client(
        create_server(
            clock=clock,
            financials_source=source,
            filing_source=filing_source,
            cache=cache,
        )
    ) as client:
        result = await client.call_tool("get_company_financials", {"symbol": "OGDC"})
    assert result.structured_content is not None
    return result.structured_content


async def test_tool_enriches_with_filing(parsed_filing) -> None:
    filing_source = StubFilingSource(parsed_filing)

    payload = await call_tool_financials(clock=FakeClock(), filing_source=filing_source)

    assert payload["ok"] is True
    financials = payload["financials"]
    page = company_page_financials()
    assert financials["last_dividend"] == pytest.approx(5.00)
    assert financials["book_value_per_share"] == pytest.approx(366.81, abs=0.01)
    assert financials["market_cap"] == page.market_cap
    assert financials["shares_outstanding"] == page.shares_outstanding
    assert financials["eps_ttm"] == pytest.approx(page.eps_ttm)

    info = financials["filing"]
    assert info["status"] == "parsed"
    assert info["period_label"] == "Q1 2027"
    assert info["period_end"] == "2026-09-30"
    assert "last_dividend" in info["fields_used"]
    assert info["source"]["url"] == FILING_SOURCE.url
    assert filing_source.calls == 1

    missing = {entry["field"] for entry in financials["missing_fields"]}
    assert "last_dividend" not in missing
    assert "book_value_per_share" not in missing


async def test_tool_reports_not_indexed_without_network() -> None:
    http = SpyHttp()
    filing_source = PSXFilingsSource(http=http, registry={})

    payload = await call_tool_financials(clock=FakeClock(), filing_source=filing_source)

    assert payload["ok"] is True
    assert http.calls == 0
    info = payload["financials"]["filing"]
    assert info["status"] == "not_indexed"
    assert "no filing is registered" in " ".join(info["notes"]).lower()
    assert payload["financials"]["last_dividend"] is None


async def test_tool_falls_back_on_filing_parse_failure() -> None:
    filing_source = StubFilingSource(
        failure=QuoteSourceError(ErrorKind.PARSE_FAILURE, "the filing was inconsistent")
    )

    payload = await call_tool_financials(clock=FakeClock(), filing_source=filing_source)

    assert payload["ok"] is True
    assert payload["error"] is None
    financials = payload["financials"]
    assert financials["eps_ttm"] == pytest.approx(61.04)
    assert financials["last_dividend"] is None
    info = financials["filing"]
    assert info["status"] == "parse_failure"
    assert info["error"]["kind"] == "parse_failure"
    assert "never fails the tool" in " ".join(info["notes"])


async def test_tool_falls_back_on_filing_source_unavailable() -> None:
    filing_source = StubFilingSource(
        failure=QuoteSourceError(ErrorKind.SOURCE_UNAVAILABLE, "PSX is down")
    )

    payload = await call_tool_financials(clock=FakeClock(), filing_source=filing_source)

    assert payload["ok"] is True
    info = payload["financials"]["filing"]
    assert info["status"] == "source_unavailable"
    assert info["error"]["kind"] == "source_unavailable"


async def test_no_filing_source_keeps_the_old_payload_shape() -> None:
    payload = await call_tool_financials(clock=FakeClock())

    assert "filing" not in payload["financials"]


async def test_filing_is_parsed_once_and_cached_for_24h(parsed_filing) -> None:
    clock = FakeClock()
    filing_source = StubFilingSource(parsed_filing)
    financials_source = StubFinancialsSource(company_page_financials())
    filing_cache = AsyncTTLCache(
        clock=clock,
        config=CacheConfig(fundamentals_ttl_seconds=86_400.0),
    )

    first = await get_company_financials(
        financials_source,
        "OGDC",
        requested_at=clock(),
        filing_source=filing_source,
        filing_cache=filing_cache,
    )
    clock.advance(3_600)
    second = await get_company_financials(
        financials_source,
        "OGDC",
        requested_at=clock(),
        filing_source=filing_source,
        filing_cache=filing_cache,
    )
    clock.advance(86_400)
    third = await get_company_financials(
        financials_source,
        "OGDC",
        requested_at=clock(),
        filing_source=filing_source,
        filing_cache=filing_cache,
    )

    assert first.financials is not None
    assert second.financials is not None
    assert third.financials is not None
    assert first.financials.last_dividend == pytest.approx(5.00)
    assert second.financials.last_dividend == pytest.approx(5.00)
    assert filing_source.calls == 2


async def test_filing_failures_are_not_cached() -> None:
    filing_source = StubFilingSource(
        failure=QuoteSourceError(ErrorKind.PARSE_FAILURE, "bad filing")
    )
    financials_source = StubFinancialsSource(company_page_financials())
    filing_cache = AsyncTTLCache(config=CacheConfig(fundamentals_ttl_seconds=86_400.0))

    for _ in range(2):
        response = await get_company_financials(
            financials_source,
            "OGDC",
            filing_source=filing_source,
            filing_cache=filing_cache,
        )
        assert response.ok is True
        assert response.financials is not None
        assert response.financials.filing is not None
        assert response.financials.filing.status is FilingStatus.PARSE_FAILURE

    assert filing_source.calls == 2


async def test_source_raises_parse_failure_for_corrupt_pdf(respx_mock: respx.MockRouter) -> None:
    respx_mock.get(PDF_URL).mock(return_value=httpx.Response(200, content=b"%PDF-1.4 garbage"))
    source = PSXFilingsSource(
        http=PoliteHttpClient(policy=PDF_POLICY, sleep=_no_sleep, jitter=lambda: 0.0)
    )

    with pytest.raises(QuoteSourceError) as excinfo:
        await source.get_filing_financials("OGDC")

    assert excinfo.value.kind is ErrorKind.PARSE_FAILURE


async def test_source_wraps_transport_failure_as_source_unavailable(
    respx_mock: respx.MockRouter,
) -> None:
    respx_mock.get(PDF_URL).mock(side_effect=httpx.ConnectError("down"))
    source = PSXFilingsSource(
        http=PoliteHttpClient(policy=PDF_POLICY, sleep=_no_sleep, jitter=lambda: 0.0)
    )

    with pytest.raises(QuoteSourceError) as excinfo:
        await source.get_filing_financials("OGDC")

    assert excinfo.value.kind is ErrorKind.SOURCE_UNAVAILABLE


async def test_source_downloads_the_registered_pdf(
    respx_mock: respx.MockRouter,
    filing_bytes: bytes,
    parsed_filing,
    monkeypatch,
) -> None:
    import psx_mcp.sources.pdf_filing as pdf_filing

    route = respx_mock.get(PDF_URL).mock(
        return_value=httpx.Response(
            200,
            content=filing_bytes,
            headers={"content-type": "application/pdf"},
        )
    )
    captured: dict[str, object] = {}

    def fake_parse(data: bytes, symbol: str, source: SourceRef, **kwargs):
        captured["data"] = data
        captured["symbol"] = symbol
        captured["source"] = source
        captured["kwargs"] = kwargs
        return parsed_filing

    monkeypatch.setattr(pdf_filing, "parse_filing_pdf", fake_parse)
    source = PSXFilingsSource(
        http=PoliteHttpClient(policy=PDF_POLICY, sleep=_no_sleep, jitter=lambda: 0.0)
    )

    filing = await source.get_filing_financials("OGDC")

    assert filing is parsed_filing
    assert captured["data"] == filing_bytes
    assert captured["symbol"] == "OGDC"
    assert captured["source"] == FILING_SOURCE
    kwargs = captured["kwargs"]
    assert isinstance(kwargs, dict)
    assert "Quarterly Report" in kwargs["document_title"]
    assert kwargs["announced_on"] == date(2026, 10, 30)
    assert route.calls[0].request.headers["accept"] == "application/pdf"


async def _no_sleep(_: float) -> None:
    return None
