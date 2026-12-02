# Fixtures

Recorded source payloads used by the offline test suite. Tests replay these
files with `respx`; they never call the network.

## `psx_portal/company_OGDC.html`

Real HTML response from the PSX Data Portal company page.

| | |
|---|---|
| URL | `https://dps.psx.com.pk/company/OGDC` |
| Captured | 2026-11-29 (one request, HTTP 200, 73,573 bytes) |
| Symbol | `OGDC` — Oil & Gas Development Company Limited |
| Data session | Friday 2026-11-27, "as of" 4:49 PM PKT |

The page is the server-rendered source used by `src/psx_mcp/sources/psx_portal.py`.
The client reads this quote block:

| Selector | Meaning | Domain field |
|---|---|---|
| `.quote__name` | Company name | `quote.name` |
| `.quote__sector span` | PSX sector | `quote.sector` |
| `.quote__close` | Last price (`Rs.310.02`) | `quote.price` |
| `.change__value` | Absolute change | `quote.change` |
| `.change__percent` | Percent change (`(-0.11%)`) | `quote.change_percent` |
| `.quote__date` | Source data time (`^ As of Fri, Nov 27, 2026 4:49 PM`) | `quote.data_timestamp` |
| `.stats_label` / `.stats_value` in `[data-name="REG"]` | `Open`, `High`, `Low`, `Volume`, `LDCP` | `quote.open`, `high`, `low`, `volume`, `previous_close` |
| `<title>` prefix | Page symbol guard (`OGDC - Stock quote …`) | must match the requested symbol |

The PSX Data Portal's historical JSON endpoints (`/market-watch`, `/symbols`,
`/timeseries/eod/<symbol>`, `/timeseries/int/<symbol>`) returned `404` on the
capture date, which is why the client parses HTML instead.

Note: PSX's site displays a legal notice restricting unauthorised
redistribution/commercial use of its market data. The maintainer has accepted
the risk of keeping real fixtures for test fidelity; the decision and takedown
rules are recorded in [`docs/source-policy.md`](../docs/source-policy.md).

## `psx_portal/kse100.html` → `src/psx_mcp/data/kse100.json`

The canonical KSE-100 symbol index used by `search_symbol`. Two artifacts are
committed because they serve different purposes:

| Artifact | Purpose | Shipped in the wheel |
|---|---|---|
| `fixtures/psx_portal/kse100.html` | Raw index page, for provenance and re-parsing | No |
| `src/psx_mcp/data/kse100.json` | Normalized runtime dataset, loaded offline | Yes |

The runtime module loads the JSON through `importlib.resources`, so the index
works from an installed package as well as from the source tree. The HTML is
kept only so the normalized rows can be audited against what PSX served.

| | |
|---|---|
| Index URL | `https://dps.psx.com.pk/indices/KSE100` |
| Captured | 2026-11-29 (one request, HTTP 200, 73,948 bytes) |
| Rows | 100 constituents (`row_count` in the JSON) |
| Sector URL | `https://dps.psx.com.pk/company/<SYMBOL>` |
| Sectors captured | 100 of 100; each page fetched once, sequentially, with a 0.3 s delay |
| Dataset version | `2026-11-29` (`version` in the JSON) |

Each row carries `symbol`, `name`, and `sector`. The index page has no sector
column, so sectors come from each company page's `.quote__sector span`
(`OIL & GAS EXPLORATION COMPANIES`, `COMMERCIAL BANKS`, ...). A sector that
cannot be read is written as `null` and is never inferred; the dataset records
`row_count` and `sectors_captured` so a partial capture is visible.

Refresh the dataset with:

```bash
uv run python scripts/capture_kse100.py               # list + sectors
uv run python scripts/capture_kse100.py --no-sectors  # list only, keep sectors
```

The script refuses to write a dataset unless it parses exactly 100 rows.

The same legal-notice caveat applies: this is a development artifact kept under
the accepted-risk decision in [`docs/source-policy.md`](../docs/source-policy.md).

## `psx_filings/OGDC-2026Q1-quarterly-report.pdf`

Real PSX quarterly filing used by the offline PDF-parser tests in
`tests/test_pdf_filing.py`. Provenance is recorded alongside it in
`OGDC-2026Q1-quarterly-report.provenance.json`:

| | |
|---|---|
| URL | `https://dps.psx.com.pk/download/document/288050.pdf` |
| Document | 288050 — "Transmission of Quarterly Report for the Period Ended September 30, 2026" |
| Announced | 2026-10-30 |
| Retrieved | 2026-11-30 |
| Size / pages | 1,882,032 bytes, 64 pages |
| SHA-256 | `7578698baff711412a7725ca158866b88aa4134e255d2c484fad4a075060b515` |

The parser reads text lines (`extract_text()`), not `extract_tables()`: the
statements contain merged cells that make table extraction unreliable. It reads
only the first (unconsolidated) occurrence of each anchor, so the consolidated
section later in the report is ignored. The `.pdf` file is committed unchanged;
tests verify the anchors offline and never download it.

## `psx_main_site/market_summary.html`

Minimized excerpt of the PSX main-site market summary used as the live suite's
second price surface.

| | |
|---|---|
| URL | `https://www.psx.com.pk/market-summary/` |
| Captured | 2026-12-02 (one request, HTTP 200, 804,550 bytes) |
| Kept | Three sector tables (`COMMERCIAL BANKS`, `OIL & GAS EXPLORATION COMPANIES`, `FUTURE CONTRACTS`), two or three data rows each, 2,501 bytes |
| Why minimized | The full page is 800 KB; the parser only needs the sector-table header and `data-srip` row shape |

The parser reads the header row (`SCRIP`, `LDCP`, `OPEN`, `HIGH`, `LOW`,
`CURRENT`, `CHANGE`, `VOLUME`) and each row's `data-srip` attribute. The
`FUTURE CONTRACTS` rows keep their `-DEC` suffix so the parser proves it
carries contract symbols without treating them as spot tickers. A blank
`CHANGE` cell means a flat close and is parsed as `0.0`.

## Takedown and attribution

These fixtures are real PSX content, kept for offline test fidelity under the
maintainer's accepted-risk decision. Source: Pakistan Stock Exchange (PSX) and
the PSX Data Portal, delayed approximately 5 minutes; this project is not
affiliated with, endorsed by, or licensed by PSX.

If PSX asks for removal, delete the affected fixture and replace the test with a
minimized or synthetic sample. The offline suite must keep passing; it must not
start calling the network. See
[`docs/source-policy.md`](../docs/source-policy.md).

