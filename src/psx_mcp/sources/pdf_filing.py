"""PDF financial-statement parser and filing source.

This module is the only place that knows about PSX filing PDFs: how to read
their pages, which text anchors mark each figure, and how to reject a filing
whose numbers are inconsistent. Callers receive a validated
:class:`~psx_mcp.models.FilingFinancials` or a typed
:class:`~psx_mcp.errors.QuoteSourceError`; no raw page text or page number
ever leaves this module.

Parsing is deliberately conservative. Mandatory anchors (period end, both
quarterly EPS figures, and the three equity components) must be present and
arithmetically consistent, otherwise the whole filing fails with
``parse_failure`` rather than returning a partial object. Optional fields
(dividend, market cap, shares) are ``None`` with a reason in
``missing_fields`` when absent; they are never guessed.

The first occurrence of each anchor is used. PSX reports contain an
unconsolidated section followed by a consolidated section, and the two can
disagree slightly, so later occurrences are ignored rather than merged.
"""

import io
import json
import math
import re
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from importlib.resources import files
from pathlib import Path

import httpx
import pdfplumber
from pydantic import BaseModel, Field, ValidationError

from psx_mcp.errors import ErrorKind, QuoteSourceError
from psx_mcp.models import FilingFinancials, MissingField, SourceRef
from psx_mcp.sources.http import HttpPolicy, PoliteHttpClient

SOURCE_NAME = "PSX filing (quarterly report)"
REGISTRY_SOURCE_NAME = "PSX filings registry"
ANNOUNCEMENTS_URL = "https://dps.psx.com.pk/announcements"
REGISTRY_RESOURCE = ("data", "filings.json")
PDF_POLICY = HttpPolicy(
    max_attempts=1,
    max_transport_retries=0,
    timeout_seconds=300.0,
    total_timeout_seconds=300.0,
)
_MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}
_PERIOD_END = re.compile(
    r"(?:As at|quarter ended)\s+(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})",
    re.IGNORECASE,
)
_EPS_LINE = re.compile(
    r"^Earnings per share[^\n]*?(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s*$",
    re.MULTILINE,
)
_COMMA_NUMBER = re.compile(r"\d{1,3}(?:,\d{3})+")
_SUBTOTAL_LINE = re.compile(r"^\s*(\d{1,3}(?:,\d{3})+)\s+(\d{1,3}(?:,\d{3})+)\s*$")
_EQUITY_LABELS = ("Share capital", "Reserves", "Unappropriated profit")
_DIVIDEND = re.compile(
    r"cash dividend of Rs\s*([\d,]+(?:\.\d+)?)\s+per share",
    re.IGNORECASE,
)
_MARKET_CAP = re.compile(
    r"market capitalization,\s*at Rs\s*([\d,]+(?:\.\d+)?)\s+billion as of "
    r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})",
    re.IGNORECASE,
)
_AVERAGE_SHARES = re.compile(
    r"Average number of shares outstanding during the quarter[^\n]*?"
    r"(\d{1,3}(?:,\d{3})+)",
    re.IGNORECASE,
)
MAX_ABS_EPS = 10_000.0
BILLION = 1_000_000_000


class FilingRegistryEntry(BaseModel):
    """One committed registry entry for a symbol's filing PDF."""

    url: str = Field(min_length=1)
    title: str = Field(min_length=1)
    announced_on: date | None = None


class _FilingRegistry(BaseModel):
    filings: dict[str, FilingRegistryEntry]


@lru_cache(maxsize=1)
def load_filing_registry() -> dict[str, FilingRegistryEntry]:
    """Load the committed symbol → filing registry from the installed package."""
    resource = files("psx_mcp").joinpath(*REGISTRY_RESOURCE)
    payload = json.loads(resource.read_text(encoding="utf-8"))
    registry = _FilingRegistry.model_validate(payload)
    return {symbol.strip().upper(): entry for symbol, entry in registry.filings.items()}


class PSXFilingsSource:
    """Fetch a registered PSX filing PDF and parse it into typed financials.

    A symbol absent from the registry returns ``None`` without any network
    call. ``local_dir`` is an operator/developer override that reads
    ``<SYMBOL>.pdf`` from disk instead of the registered URL; it is useful for
    offline checks because PSX serves filing PDFs slowly.
    """

    def __init__(
        self,
        http: PoliteHttpClient | None = None,
        *,
        registry: Mapping[str, FilingRegistryEntry] | None = None,
        local_dir: str | Path | None = None,
    ) -> None:
        self._http = http or PoliteHttpClient(policy=PDF_POLICY)
        self._registry = dict(registry) if registry is not None else load_filing_registry()
        self._local_dir = Path(local_dir) if local_dir is not None else None

    def source_ref(self, symbol: str) -> SourceRef:
        entry = self._registry.get(symbol.strip().upper())
        if entry is None:
            return SourceRef(name=REGISTRY_SOURCE_NAME, url=ANNOUNCEMENTS_URL)
        return SourceRef(name=SOURCE_NAME, url=entry.url)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def get_filing_financials(self, symbol: str) -> FilingFinancials | None:
        normalized = symbol.strip().upper()
        entry = self._registry.get(normalized)
        if entry is None:
            return None

        data = await self._read(normalized, entry)
        return parse_filing_pdf(
            data,
            normalized,
            self.source_ref(normalized),
            document_title=entry.title,
            announced_on=entry.announced_on,
        )

    async def _read(self, symbol: str, entry: FilingRegistryEntry) -> bytes:
        if self._local_dir is not None:
            path = self._local_dir / f"{symbol}.pdf"
            try:
                return path.read_bytes()
            except OSError as exc:
                raise QuoteSourceError(
                    ErrorKind.SOURCE_UNAVAILABLE,
                    f"The local filing override {path} could not be read; no filing "
                    "financials were fabricated.",
                ) from exc

        response = await self._http.get(entry.url, headers={"Accept": "application/pdf"})
        try:
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise QuoteSourceError(
                ErrorKind.SOURCE_UNAVAILABLE,
                "The PSX filing PDF could not be downloaded; no filing financials were fabricated.",
            ) from exc
        return response.content


def parse_filing_pdf(
    data: bytes,
    symbol: str,
    source: SourceRef,
    *,
    document_title: str | None = None,
    announced_on: date | None = None,
) -> FilingFinancials:
    """Parse a filing PDF into validated financials, raising on any drift."""
    pages = extract_filing_pages(data)
    return parse_filing_pages(
        pages,
        symbol,
        source,
        document_title=document_title,
        announced_on=announced_on,
    )


def extract_filing_pages(data: bytes) -> list[str]:
    """Extract per-page text from PDF bytes, wrapping reader failures."""
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            pages = [page.extract_text() or "" for page in pdf.pages]
    except Exception as exc:  # pdfminer raises several unrelated exception types
        raise _parse_error(
            "The filing PDF could not be read; it may be corrupt, encrypted, or scanned "
            "without a text layer. No financials were fabricated."
        ) from exc
    if not pages:
        raise _parse_error("The filing PDF has no readable pages. No financials were fabricated.")
    return pages


def parse_filing_pages(
    pages: Sequence[str],
    symbol: str,
    source: SourceRef,
    *,
    document_title: str | None = None,
    announced_on: date | None = None,
) -> FilingFinancials:
    """Parse already-extracted page text; exposed so tests can mutate anchors."""
    period_end = _period_end(pages)
    eps_current, eps_year_ago = _quarterly_eps(pages)
    total_equity = _total_equity(pages)
    dividend = _dividend_per_share(pages)
    market_cap = _market_cap(pages)
    shares = _average_shares(pages)

    missing = [MissingField(field="eps_annual", reason=_ANNUAL_EPS_NOTE)]
    if dividend is None:
        missing.append(
            MissingField(
                field="last_dividend",
                reason=(
                    "The filing did not contain a readable 'cash dividend of Rs ... per "
                    "share' declaration; no dividend was guessed."
                ),
            )
        )
    if market_cap is None:
        missing.append(
            MissingField(
                field="market_cap",
                reason=(
                    "The filing did not contain a readable period-end market-capitalization "
                    "sentence; no market cap was guessed."
                ),
            )
        )
    if shares is None:
        missing.append(
            MissingField(
                field="shares_outstanding",
                reason=(
                    "The filing did not contain a readable average-shares-outstanding line; "
                    "shares were not guessed."
                ),
            )
        )

    book_value: float | None = None
    book_value_note: str | None = None
    if shares is not None:
        book_value = round(total_equity / shares, 2) + 0.0
        book_value_note = (
            "Derived as total equity "
            f"(Rs {total_equity:,.0f}) divided by average shares outstanding "
            f"({shares:,}). Uses average shares, not period-end shares; this is a "
            "derived figure, not a PSX-published book value."
        )
    else:
        missing.append(
            MissingField(
                field="book_value_per_share",
                reason=(
                    "Book value per share needs total equity and a share count; the filing "
                    "did not publish readable average shares, so it was not derived."
                ),
            )
        )

    try:
        return FilingFinancials(
            symbol=symbol.strip().upper(),
            period_end=period_end,
            period_label=_period_label(period_end),
            eps_current_quarter=eps_current,
            eps_year_ago_quarter=eps_year_ago,
            pe_inputs_note=(
                "The filing publishes no share price, so P/E is not computed and no price "
                "or P/E is invented. P/E = price / TTM EPS; apply a market price to the "
                f"filed EPS inputs (current quarter {eps_current:.2f}, year-ago quarter "
                f"{eps_year_ago:.2f})."
            ),
            dividend_per_share=dividend,
            market_cap=market_cap[0] if market_cap is not None else None,
            market_cap_as_of=market_cap[1] if market_cap is not None else None,
            market_cap_note=market_cap[2] if market_cap is not None else None,
            shares_outstanding=shares,
            total_equity=total_equity,
            book_value_per_share=book_value,
            book_value_note=book_value_note,
            missing_fields=missing,
            source=source,
            document_title=document_title,
            announced_on=announced_on,
            notes=[
                "Parsed from the first occurrence of each anchor; the consolidated section "
                "later in the same report was ignored."
            ],
        )
    except ValidationError as exc:
        raise _parse_error(
            "The filing's parsed values failed validation; no partial object was returned."
        ) from exc


_ANNUAL_EPS_NOTE = (
    "The quarterly filing does not publish a full-year EPS figure; annual EPS is "
    "null rather than inferred."
)


def _parse_error(message: str) -> QuoteSourceError:
    return QuoteSourceError(ErrorKind.PARSE_FAILURE, message)


def _period_end(pages: Sequence[str]) -> date:
    for text in pages:
        match = _PERIOD_END.search(text)
        if match is None:
            continue
        day, month_text, year = match.groups()
        return _date_from_parts(day, month_text, year, match.group(0))
    raise _parse_error(
        "The filing did not contain a readable period end ('As at' or 'quarter ended'). "
        "No financials were fabricated."
    )


def _date_from_parts(day: str, month_text: str, year: str, context: str) -> date:
    month = _MONTHS.get(month_text[:3].lower())
    if month is None:
        raise _parse_error(f"Unrecognised month in filing date: {context!r}.")
    try:
        return date(int(year), month, int(day))
    except ValueError as exc:
        raise _parse_error(f"Invalid filing date: {context!r}.") from exc


def _dividend_per_share(pages: Sequence[str]) -> float | None:
    for text in pages:
        match = _DIVIDEND.search(text)
        if match is None:
            continue
        try:
            value = float(match.group(1).replace(",", ""))
        except ValueError as exc:
            raise _parse_error("The filing's dividend figure was not numeric.") from exc
        if not math.isfinite(value) or not 0 <= value < 1_000:
            raise _parse_error(
                f"The filing's dividend per share {value:g} is implausible; refusing it."
            )
        return value
    return None


def _market_cap(pages: Sequence[str]) -> tuple[float, date, str] | None:
    for text in pages:
        match = _MARKET_CAP.search(text)
        if match is None:
            continue
        raw, day, month_text, year = match.groups()
        as_of = _date_from_parts(day, month_text, year, match.group(0))
        try:
            value = Decimal(raw.replace(",", "")) * BILLION
        except InvalidOperation as exc:
            raise _parse_error("The filing's market-cap figure was not numeric.") from exc
        if value <= 0:
            raise _parse_error("The filing's market-cap figure was not positive.")
        note = (
            f"Prose figure from the directors' review: Rs {raw} billion as of "
            f"{as_of:%d %B %Y}. It is rounded to billions (about four significant "
            "figures) and is not a period-end closing price multiplied by shares."
        )
        return float(value), as_of, note
    return None


def _average_shares(pages: Sequence[str]) -> int | None:
    for text in pages:
        match = _AVERAGE_SHARES.search(text)
        if match is None:
            continue
        value = _int(match.group(1)) * 1000
        if value <= 0:
            raise _parse_error("The filing's average share count was not positive.")
        return value
    return None


def _quarterly_eps(pages: Sequence[str]) -> tuple[float, float]:
    for text in pages:
        match = _EPS_LINE.search(text)
        if match is None:
            continue
        current = float(match.group(1))
        year_ago = float(match.group(2))
        if (
            not math.isfinite(current)
            or not math.isfinite(year_ago)
            or abs(current) >= MAX_ABS_EPS
            or abs(year_ago) >= MAX_ABS_EPS
        ):
            raise _parse_error(
                f"The filing's EPS figures ({current:g}, {year_ago:g}) are implausible."
            )
        return current, year_ago
    raise _parse_error(
        "The filing did not contain a readable 'Earnings per share' line with current "
        "and year-ago values. No financials were fabricated."
    )


def _total_equity(pages: Sequence[str]) -> float:
    for text in pages:
        lines = text.splitlines()
        components: dict[str, int] = {}
        for label in _EQUITY_LABELS:
            for line in lines:
                if line.startswith(label):
                    numbers = _COMMA_NUMBER.findall(line)
                    if not numbers:
                        break
                    components[label] = _int(numbers[0])
                    break
        if len(components) != len(_EQUITY_LABELS):
            continue

        printed = _printed_subtotal(lines)
        if printed is None:
            raise _parse_error(
                "The filing's equity components were found but the printed subtotal was "
                "missing; consistency could not be verified."
            )
        derived = sum(components.values())
        if derived != printed:
            raise _parse_error(
                "The filing's equity components do not sum to the printed subtotal "
                f"({derived:,} vs {printed:,} thousands); refusing a partial or "
                "inconsistent object."
            )
        total = printed * 1000
        if total <= 0:
            raise _parse_error("The filing's total equity was not positive.")
        return float(total)

    raise _parse_error(
        "The filing did not contain readable share capital, reserves, and unappropriated "
        "profit lines. No financials were fabricated."
    )


def _printed_subtotal(lines: Sequence[str]) -> int | None:
    start = next(
        (index for index, line in enumerate(lines) if line.startswith("Unappropriated profit")),
        None,
    )
    if start is None:
        return None
    for line in lines[start + 1 :]:
        match = _SUBTOTAL_LINE.match(line)
        if match is not None:
            return _int(match.group(1))
    return None


def _int(text: str) -> int:
    return int(text.replace(",", ""))


def _period_label(period_end: date) -> str:
    """Map a Pakistani fiscal quarter-end to its ``Qn YYYY`` label."""
    quarter = ((period_end.month - 7) % 12) // 3 + 1
    fiscal_year = period_end.year + (1 if period_end.month >= 7 else 0)
    return f"Q{quarter} {fiscal_year}"
