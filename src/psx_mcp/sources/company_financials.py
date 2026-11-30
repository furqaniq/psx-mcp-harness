"""Company financials source client.

The PSX Data Portal company page is the only source this module knows. It
parses the page's stats panel, equity profile, and annual/quarterly financial
tables into a validated :class:`~psx_mcp.models.CompanyFinancials`; raw table
shapes never leave this module.

Only ``eps_ttm`` is derived. It rolls the latest annual EPS forward with the
published quarterly EPS rows (``FY - year-ago quarter + latest quarter``) and
is never silently replaced by the annual figure. Figures the page does not
publish, such as dividend yield or book value per share, are returned as
``None`` with a reason in ``missing_fields`` instead of a guessed value.
"""

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup, Tag

from psx_mcp.errors import ErrorKind, QuoteSourceError
from psx_mcp.models import CompanyFinancials, MissingField, SourceRef
from psx_mcp.sources.http import PoliteHttpClient

COMPANY_PAGE_URL = "https://dps.psx.com.pk/company/{symbol}"
SOURCE_NAME = "PSX Data Portal (company financials)"
PAKISTAN_TZ = ZoneInfo("Asia/Karachi")
PE_PLAUSIBLE_MIN = 0.0
PE_PLAUSIBLE_MAX = 500.0
_QUARTER_LABEL = re.compile(r"^Q([1-4])\s+(\d{4})$", re.IGNORECASE)
_STAT_LABEL = re.compile(r"[^A-Z0-9/]+")

DIVIDEND_YIELD_NOTE = (
    "The PSX company page has no structured dividend-yield field. Announcement "
    "prose was not scraped for a number, so dividend yield is null rather than guessed."
)
LAST_DIVIDEND_NOTE = (
    "The PSX company page has no structured dividend-per-share field. Announcement "
    "prose was not scraped for a number, so the last dividend is null rather than guessed."
)
BOOK_VALUE_NOTE = (
    "The PSX company page does not publish book value per share, and it has no "
    "book-value or price-to-book field to derive it from; the value is null rather than guessed."
)


class _SymbolMismatch(ValueError):
    """The page returned for a symbol belongs to a different symbol."""


class PSXFinancialsSource:
    """Fetch and parse company financials from the PSX Data Portal."""

    def __init__(self, http: PoliteHttpClient | None = None) -> None:
        self._http = http or PoliteHttpClient()

    def source_ref(self, symbol: str) -> SourceRef:
        return SourceRef(name=SOURCE_NAME, url=_page_url(symbol))

    async def aclose(self) -> None:
        await self._http.aclose()

    async def get_financials(self, symbol: str) -> CompanyFinancials:
        normalized = symbol.strip().upper()
        response = await self._http.get(_page_url(normalized))

        if response.status_code == 404:
            raise _unknown_symbol(normalized)

        try:
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise QuoteSourceError(
                ErrorKind.SOURCE_UNAVAILABLE,
                "PSX Data Portal is unavailable; no financials were fabricated.",
            ) from exc

        try:
            return parse_company_financials(response.text, normalized)
        except _SymbolMismatch as exc:
            raise _unknown_symbol(normalized) from exc
        except ValueError as exc:
            raise QuoteSourceError(
                ErrorKind.PARSE_FAILURE,
                "PSX Data Portal company financials did not match the expected shape.",
            ) from exc


def parse_company_financials(html: str, symbol: str) -> CompanyFinancials:
    """Parse a company page into typed financials, raising ``ValueError`` on drift."""
    soup = BeautifulSoup(html, "html.parser")
    details = soup.select_one(".quote__details")
    if not isinstance(details, Tag):
        raise ValueError("missing company quote block")

    title = soup.title.get_text(" ", strip=True) if soup.title is not None else ""
    if title.partition(" - ")[0].strip().upper() != symbol:
        raise _SymbolMismatch(f"page title does not identify {symbol}")

    name = _required_text(details, ".quote__name")
    sector = _required_text(details, ".quote__sector span")
    data_timestamp = _page_timestamp(soup)

    missing: list[MissingField] = []
    pe_ratio = _pe_ratio(soup, missing)
    market_cap, market_cap_note, shares = _equity_profile(soup, missing)
    annual_series, quarterly_series = _eps_series(soup, missing)
    annual = _select_latest_annual(annual_series)
    latest_quarter = _select_latest_quarter(quarterly_series)
    eps_ttm, eps_ttm_basis = _derive_eps_ttm(annual, quarterly_series)
    if eps_ttm is None:
        missing.append(MissingField(field="eps_ttm", reason=eps_ttm_basis))

    if data_timestamp is None:
        missing.append(
            MissingField(
                field="data_timestamp",
                reason=(
                    "The page did not publish an as-of or last-updated timestamp; "
                    "financial periods are shown as published."
                ),
            )
        )

    missing.extend(
        [
            MissingField(field="dividend_yield", reason=DIVIDEND_YIELD_NOTE),
            MissingField(field="last_dividend", reason=LAST_DIVIDEND_NOTE),
            MissingField(field="book_value_per_share", reason=BOOK_VALUE_NOTE),
        ]
    )

    return CompanyFinancials(
        symbol=symbol,
        name=name,
        sector=sector,
        eps_ttm=eps_ttm,
        eps_ttm_basis=eps_ttm_basis,
        eps_latest_quarter=latest_quarter[0] if latest_quarter is not None else None,
        eps_latest_quarter_label=latest_quarter[1] if latest_quarter is not None else None,
        eps_latest_annual=annual[0] if annual is not None else None,
        eps_latest_annual_fiscal_year=annual[1] if annual is not None else None,
        pe_ratio_ttm=pe_ratio,
        dividend_yield=None,
        last_dividend=None,
        market_cap=market_cap,
        market_cap_unit="PKR",
        market_cap_note=market_cap_note,
        shares_outstanding=shares,
        book_value_per_share=None,
        data_timestamp=data_timestamp,
        missing_fields=missing,
    )


def _page_url(symbol: str) -> str:
    return COMPANY_PAGE_URL.format(symbol=quote(symbol.strip().upper(), safe=""))


def _unknown_symbol(symbol: str) -> QuoteSourceError:
    return QuoteSourceError(
        ErrorKind.UNKNOWN_SYMBOL,
        f"Symbol {symbol!r} was not found on the PSX Data Portal.",
    )


def _required_text(root: Tag, selector: str) -> str:
    element = root.select_one(selector)
    if not isinstance(element, Tag):
        raise ValueError(f"missing {selector}")
    text = element.get_text(" ", strip=True)
    if not text:
        raise ValueError(f"empty {selector}")
    return text


def _normalize_label(text: str) -> str:
    return " ".join(_STAT_LABEL.sub(" ", text.upper()).split())


def _find_stat(section: Tag, prefix: str) -> str | None:
    for item in section.select(".stats_item"):
        label = item.select_one(".stats_label")
        value = item.select_one(".stats_value")
        if not isinstance(label, Tag) or not isinstance(value, Tag):
            continue
        if _normalize_label(label.get_text(" ", strip=True)).startswith(prefix):
            return value.get_text(" ", strip=True)
    return None


def _pe_ratio(soup: BeautifulSoup, missing: list[MissingField]) -> float | None:
    panel = soup.select_one('.quote__stats .tabs__panel[data-name="REG"]')
    if not isinstance(panel, Tag):
        missing.append(
            MissingField(
                field="pe_ratio_ttm",
                reason="The page has no regular-market stats panel, so P/E could not be read.",
            )
        )
        return None

    raw = _find_stat(panel, "P/E RATIO")
    if raw is None:
        missing.append(
            MissingField(
                field="pe_ratio_ttm",
                reason="The page did not publish a P/E Ratio (TTM); no P/E was estimated.",
            )
        )
        return None

    try:
        value = _number(raw)
    except ValueError:
        missing.append(
            MissingField(
                field="pe_ratio_ttm",
                reason=f"The published P/E value {raw!r} was not numeric; no P/E was estimated.",
            )
        )
        return None

    if not PE_PLAUSIBLE_MIN <= value <= PE_PLAUSIBLE_MAX:
        missing.append(
            MissingField(
                field="pe_ratio_ttm",
                reason=(
                    f"The published P/E {value:g} is outside the plausible "
                    f"{PE_PLAUSIBLE_MIN:g}-{PE_PLAUSIBLE_MAX:g} range; null was returned "
                    "rather than an implausible value."
                ),
            )
        )
        return None
    return value


def _equity_profile(
    soup: BeautifulSoup,
    missing: list[MissingField],
) -> tuple[float | None, str | None, int | None]:
    section = soup.select_one("#equity")
    if not isinstance(section, Tag):
        missing.append(
            MissingField(
                field="market_cap",
                reason="The page has no Equity Profile block, so market cap is unavailable.",
            )
        )
        missing.append(
            MissingField(
                field="shares_outstanding",
                reason=(
                    "The page has no Equity Profile block, so shares outstanding are unavailable."
                ),
            )
        )
        return None, None, None

    raw_cap = _find_stat(section, "MARKET CAP")
    market_cap: float | None = None
    market_cap_note: str | None = None
    if raw_cap is None:
        missing.append(
            MissingField(
                field="market_cap",
                reason="The Equity Profile block did not publish a market-cap value.",
            )
        )
    else:
        try:
            cap_thousands = Decimal(raw_cap.replace(",", "").strip())
        except (InvalidOperation, ValueError):
            missing.append(
                MissingField(
                    field="market_cap",
                    reason=f"The published market cap {raw_cap!r} was not numeric.",
                )
            )
        else:
            if cap_thousands < 0:
                missing.append(
                    MissingField(
                        field="market_cap",
                        reason=f"The published market cap {raw_cap!r} was negative.",
                    )
                )
            else:
                market_cap = float(cap_thousands * 1000)
                market_cap_note = (
                    "Converted from the PSX page's 'Market Cap (000's)' value of "
                    f"{raw_cap} thousand to PKR by multiplying by 1,000."
                )

    raw_shares = _find_stat(section, "SHARES")
    shares: int | None = None
    if raw_shares is None:
        missing.append(
            MissingField(
                field="shares_outstanding",
                reason="The Equity Profile block did not publish a shares value.",
            )
        )
    else:
        try:
            shares = _integer(raw_shares)
        except ValueError:
            missing.append(
                MissingField(
                    field="shares_outstanding",
                    reason=f"The published share count {raw_shares!r} was not numeric.",
                )
            )

    return market_cap, market_cap_note, shares


def _eps_series(
    soup: BeautifulSoup,
    missing: list[MissingField],
) -> tuple[list[tuple[str, float]] | None, list[tuple[str, float]] | None]:
    section = soup.select_one("#financials")
    if not isinstance(section, Tag):
        reason = "The page has no Financials section, so this EPS series is unavailable."
        missing.append(MissingField(field="eps_latest_annual", reason=reason))
        missing.append(MissingField(field="eps_latest_quarter", reason=reason))
        return None, None

    return (
        _parse_eps_table(section, "Annual", "eps_latest_annual", missing),
        _parse_eps_table(section, "Quarterly", "eps_latest_quarter", missing),
    )


def _parse_eps_table(
    section: Tag,
    panel_name: str,
    field_name: str,
    missing: list[MissingField],
) -> list[tuple[str, float]] | None:
    kind = panel_name.lower()
    panel = section.select_one(f'.tabs__panel[data-name="{panel_name}"]')
    if not isinstance(panel, Tag):
        missing.append(
            MissingField(
                field=field_name,
                reason=f"The page has no {kind} EPS table, so {field_name} is unavailable.",
            )
        )
        return None

    table = panel.select_one("table")
    if not isinstance(table, Tag):
        missing.append(
            MissingField(
                field=field_name,
                reason=f"The {kind} EPS panel has no table, so {field_name} is unavailable.",
            )
        )
        return None

    head = table.find("thead")
    head_row = head.find("tr") if isinstance(head, Tag) else None
    if not isinstance(head_row, Tag):
        raise ValueError(f"missing {kind} EPS header row")
    headers = [cell.get_text(" ", strip=True) for cell in head_row.find_all("th")]
    if len(headers) < 2 or headers[0] != "":
        raise ValueError(f"unexpected {kind} EPS headers: {headers!r}")
    periods = headers[1:]

    body = table.find("tbody")
    if not isinstance(body, Tag):
        raise ValueError(f"missing {kind} EPS table body")

    eps_cells: list[Tag] | None = None
    for row in body.find_all("tr"):
        cells = row.find_all("td")
        if len(cells) != len(periods) + 1:
            raise ValueError(
                f"expected {len(periods) + 1} cells in the {kind} EPS table, got {len(cells)}"
            )
        if _normalize_label(cells[0].get_text(" ", strip=True)) == "EPS":
            eps_cells = cells[1:]
            break

    if eps_cells is None:
        missing.append(
            MissingField(
                field=field_name,
                reason=f"The {kind} table has no EPS row, so {field_name} is unavailable.",
            )
        )
        return None

    return [
        (period, _number(cell.get_text(" ", strip=True)))
        for period, cell in zip(periods, eps_cells, strict=True)
    ]


def _select_latest_annual(
    series: list[tuple[str, float]] | None,
) -> tuple[float, int] | None:
    if not series:
        return None

    candidates: list[tuple[int, float]] = []
    for label, value in series:
        year_text = label.strip()
        if not year_text.isdigit():
            raise ValueError(f"unexpected annual period label {label!r}")
        candidates.append((int(year_text), value))

    fiscal_year, value = max(candidates, key=lambda item: item[0])
    return value, fiscal_year


def _select_latest_quarter(
    series: list[tuple[str, float]] | None,
) -> tuple[float, str, int, int] | None:
    if not series:
        return None

    candidates: list[tuple[int, int, str, float]] = []
    for label, value in series:
        year, quarter = _quarter_key(label)
        candidates.append((year, quarter, label, value))

    year, quarter, label, value = max(candidates, key=lambda item: (item[0], item[1]))
    return value, label, year, quarter


def _derive_eps_ttm(
    annual: tuple[float, int] | None,
    quarterly: list[tuple[str, float]] | None,
) -> tuple[float | None, str]:
    if annual is None:
        return None, "No annual EPS is published on the page, so TTM EPS cannot be derived."
    annual_eps, annual_year = annual
    annual_label = f"FY{annual_year}"

    if not quarterly:
        return None, (
            f"Annual EPS for {annual_label} is published, but the page has no quarterly "
            "EPS table; annual EPS was not substituted for TTM."
        )

    values: dict[tuple[int, int], float] = {}
    labels: dict[tuple[int, int], str] = {}
    for label, value in quarterly:
        year, quarter = _quarter_key(label)
        values[(year, quarter)] = value
        labels[(year, quarter)] = label

    latest_year, latest_quarter = max(values, key=lambda key: (key[0], key[1]))
    latest_label = labels[(latest_year, latest_quarter)]

    if latest_year <= annual_year:
        return None, (
            f"The latest quarter ({latest_label}) falls inside the latest annual period "
            f"({annual_label}); TTM cannot be rolled forward from the published quarters, "
            "and annual EPS was not substituted for TTM."
        )
    if latest_year > annual_year + 1:
        return None, (
            f"The latest quarter ({latest_label}) is more than one fiscal year beyond "
            f"{annual_label}; the page does not publish enough quarters to derive TTM, "
            "and annual EPS was not substituted for TTM."
        )

    new_quarters = [(latest_year, quarter) for quarter in range(1, latest_quarter + 1)]
    old_quarters = [(annual_year, quarter) for quarter in range(1, latest_quarter + 1)]
    required = old_quarters + new_quarters
    absent = [key for key in required if key not in values]
    if absent:
        absent_labels = ", ".join(_quarter_label(key) for key in absent)
        return None, (
            f"Annual EPS for {annual_label} is published, but the quarterly EPS needed "
            f"to roll it forward ({absent_labels}) are missing; annual EPS was not "
            "substituted for TTM."
        )

    ttm = (
        round(
            annual_eps
            - sum(values[key] for key in old_quarters)
            + sum(values[key] for key in new_quarters),
            2,
        )
        + 0.0
    )
    pieces = [f"{annual_label} EPS {_display(annual_eps)}"]
    pieces.extend(f"- {labels[key]} EPS {_display(values[key])}" for key in old_quarters)
    pieces.extend(f"+ {labels[key]} EPS {_display(values[key])}" for key in new_quarters)
    basis = (
        "Derived as "
        + " ".join(pieces)
        + f" = {_display(ttm)} (trailing twelve months). This is a derived TTM "
        "estimate, not a PSX-published TTM EPS."
    )
    return ttm, basis


def _quarter_key(label: str) -> tuple[int, int]:
    match = _QUARTER_LABEL.match(label.strip())
    if match is None:
        raise ValueError(f"unexpected quarterly period label {label!r}")
    return int(match.group(2)), int(match.group(1))


def _quarter_label(key: tuple[int, int]) -> str:
    year, quarter = key
    return f"Q{quarter} {year}"


def _display(value: float) -> str:
    return f"{value:,.2f}"


def _number(text: str) -> float:
    cleaned = text.strip().replace(",", "").strip()
    negative = cleaned.startswith("(") and cleaned.endswith(")")
    cleaned = cleaned.strip("()").removesuffix("%").strip()
    if not cleaned:
        raise ValueError("empty number")
    value = float(cleaned)
    return -value if negative else value


def _integer(text: str) -> int:
    return int(round(_number(text)))


def _page_timestamp(soup: BeautifulSoup) -> datetime | None:
    element = soup.select_one(".quote__date")
    if not isinstance(element, Tag):
        return None
    cleaned = element.get_text(" ", strip=True)
    if cleaned.startswith("^"):
        cleaned = cleaned[1:].strip()
    if cleaned.lower().startswith("as of "):
        cleaned = cleaned[len("as of ") :].strip()
    try:
        return datetime.strptime(cleaned, "%a, %b %d, %Y %I:%M %p").replace(tzinfo=PAKISTAN_TZ)
    except ValueError:
        return None
