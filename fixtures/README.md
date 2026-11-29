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
redistribution/commercial use of its market data. Treat this fixture and the
client as development artifacts pending the ToS review tracked in issue 010.
