# psx-mcp-harness

`psx-mcp-harness` v1.0 is an MCP server that exposes Pakistan Stock Exchange
data to LLM clients over stdio or Streamable HTTP. It ships five tools —
`get_quote(symbol)`, `search_symbol(query)`, `list_sectors()`,
`get_sector_performance(sector)`, and `get_company_financials(symbol)` — with
typed domain contracts, source metadata, freshness disclosure,
machine-readable errors, a short-TTL cache with stale-serve and per-key request
coalescing, and polite HTTP access that honors `robots.txt` and backs off on
rate limits.

It is surrounded by four independent verification surfaces: a fixture-backed
reliability suite, a scheduled live suite, a Gemini tool-use eval, and a
Playwright dashboard E2E suite. The Next.js dashboard renders committed
harness results and hosts the PSX Agent chat.

> Not investment advice. Data may be delayed and is provided for informational
> purposes only.

> Data sourced from the Pakistan Stock Exchange (PSX) and the PSX Data Portal.
> Delayed approximately 5 minutes. Not affiliated with, endorsed by, or licensed
> by PSX. The maintainer accepted the scraping risk for this public portfolio
> project; see the [source, attribution, and quota policy](docs/source-policy.md).

**Project docs:** [architecture](docs/architecture.md) ·
[roadmap and milestones](docs/roadmap.md) ·
[release checklist](docs/release.md) ·
[source policy](docs/source-policy.md) ·
[live suite](docs/live-suite.md) · [tool-use eval](docs/eval.md) ·
[PSX Agent](docs/agent.md) · [dashboard E2E](docs/e2e.md) ·
[packaging](docs/packaging.md) · [deployment](docs/deployment.md) ·
[v1.0.0 changelog](CHANGELOG.md) ·
[user flows &amp; AI test cases (HTML)](PSX-MCP-Harness-user-flows.html)

## Install and run

The distribution is `psx-mcp-harness`; the import package is `psx_mcp`; the
console scripts are `psx-mcp` and `psx-mcp-harness`.

> **Do not install `psx-mcp` from PyPI.** That name belongs to a different
> project. Use `psx-mcp-harness`; `uvx psx-mcp-harness` launches this server via
> its matching console script.

The v1.0 artifacts build and verify locally, but the PyPI project
`psx-mcp-harness` does not exist yet (its JSON API returns 404) and no trusted
publisher/environment has been configured. Until the release owner
creates that project and runs the publish workflow, use a locally built wheel.
Once published, the pinned v1.0 install is:

```bash
uvx psx-mcp-harness
uvx psx-mcp-harness==1.0.0
```

The `psx-mcp` console script is an alias for the same server:

```bash
uvx --from psx-mcp-harness psx-mcp
```

Sample MCP client configuration:

```json
{
  "mcpServers": {
    "psx": {
      "command": "uvx",
      "args": ["psx-mcp-harness"]
    }
  }
}
```

A locally built wheel works without PyPI:

```bash
uv build
uvx --from ./dist/<wheel> psx-mcp
```

```json
{
  "mcpServers": {
    "psx": {
      "command": "uvx",
      "args": ["--from", "/absolute/path/to/dist/<wheel>", "psx-mcp"]
    }
  }
}
```

The `psx-eval` console script needs the eval extra:
`uvx --from 'psx-mcp-harness[eval]' psx-eval`. See
[docs/packaging.md](docs/packaging.md) for build checks, the stdio smoke test,
the release process, and PyPI trusted-publisher setup.

## Hosted Streamable HTTP

The same server can run over Streamable HTTP instead of stdio. The hosted
endpoint is `https://<service>.onrender.com/mcp`, with health and readiness at
`/health` and `/ready`. Point an MCP client at the URL instead of a command:

```json
{
  "mcpServers": {
    "psx": {
      "url": "https://<service>.onrender.com/mcp"
    }
  }
}
```

The container sets `PSX_MCP_TRANSPORT=http`; `psx-mcp` and
`uvx psx-mcp-harness` still default to stdio. Build and run the image locally:

```bash
docker build -t psx-mcp:local .
docker run --rm -p 8000:8000 psx-mcp:local
curl -fsS http://127.0.0.1:8000/health
```

Render's free tier runs 0.1 CPU / 512 MB, spins down after 15 minutes without
inbound traffic, and takes about a minute to wake. The first request after idle
may time out; retry once the health endpoint responds. `render.yaml` is the
committed Blueprint, and a maintainer must create the service from it in the
Render dashboard. See [docs/deployment.md](docs/deployment.md) for environment
variables, uvicorn-without-Docker, deploy steps, and the public-endpoint
caveats.

## Dashboard

A standalone Next.js app in `dashboard/` has two views. The status page (`/`)
renders the committed reliability and eval histories; it reads
`results/reliability/history.json` and `results/eval/history.json` at build
time. The PSX Agent (`/agent`) is a multi-turn chat that shows each tool call
before its validated answer; the browser posts to the server-side
`/api/agent` route, which proxies Gemini and MCP and keeps both credentials out
of the client. There is no database and no persistent chat history.

```bash
npm --prefix dashboard install
npm --prefix dashboard run dev
```

Open <http://localhost:3000>. For the agent, start the MCP server over HTTP and
configure the dashboard:

```bash
PSX_MCP_TRANSPORT=http PSX_MCP_PORT=8000 uv run psx-mcp
cp dashboard/.env.example dashboard/.env.local   # fill in GEMINI_API_KEY
PSX_MCP_URL=http://127.0.0.1:8000/mcp npm --prefix dashboard run dev
```

For a production build:

```bash
npm --prefix dashboard run build
npm --prefix dashboard run start
```

[`dashboard/README.md`](dashboard/README.md) covers results path resolution
(`DASHBOARD_RESULTS_DIR`), empty states, tests, the no-secrets scan, and Vercel
notes. [`docs/agent.md`](docs/agent.md) covers the agent architecture,
environment variables, request/response/error contract, security posture and
known limitations. [`docs/e2e.md`](docs/e2e.md) covers the Playwright suite: the
two temp production builds, ports, mocked agent contract, no-secrets network
assertion, CI workflow, and limitations. Run it with
`npm --prefix dashboard run test:e2e`.

## Requirements

- Python 3.12+
- [`uv`](https://docs.astral.sh/uv/)
- Node.js 22.12+ (dashboard only)

## Setup

```bash
uv sync
```

## Commands

| Purpose | Command |
|---|---|
| Run the stdio MCP server | `uv run psx-mcp` |
| Build wheel and sdist | `uv build` |
| Verify distribution contents | `uv run python scripts/verify_dist.py dist` |
| Smoke-test an installed wheel over stdio | `uv run python scripts/smoke_stdio.py /path/to/venv/bin/psx-mcp` |
| Build the production image | `docker build -t psx-mcp:local .` |
| Run the production image | `docker run --rm -p 8000:8000 psx-mcp:local` |
| Smoke-test a Streamable HTTP endpoint | `uv run python scripts/smoke_http.py http://127.0.0.1:8000` |
| Verify production image contents | `uv run python scripts/verify_image.py psx-mcp:local` |
| Run the offline test suite | `uv run pytest` |
| Run the concurrency/cache hardening suite | `uv run pytest tests/test_hardening.py` |
| Run the fixture reliability suite | `uv run pytest -m reliability` |
| Run the offline release checks | `uv run python scripts/release_check.py` (add `--skip-e2e` to skip Playwright explicitly) |
| Record reliability results | `uv run pytest -m reliability --reliability-results results/reliability/history.json` |
| Run the live suite | `uv run pytest -m live` |
| Record live results | `uv run pytest -m live --live-results results/live/history.json` |
| Run the tool-use eval | `uv run psx-eval --results results/eval/history.json` |
| Run the dashboard in development | `npm --prefix dashboard install && npm --prefix dashboard run dev` |
| Build the dashboard | `npm --prefix dashboard run build` |
| Test the dashboard | `npm --prefix dashboard test` |
| Type-check the dashboard | `npm --prefix dashboard run typecheck` |
| Scan the dashboard and built bundles for secrets | `npm --prefix dashboard run check:no-secrets` |
| Run the dashboard with the PSX Agent | `PSX_MCP_URL=http://127.0.0.1:8000/mcp npm --prefix dashboard run dev` |
| Smoke-test the built dashboard | `cd dashboard && node scripts/smoke-dashboard.mjs` |
| Run the dashboard Playwright E2E suite | `npm --prefix dashboard run test:e2e` |
| Lint | `uv run ruff check .` |
| Check formatting | `uv run ruff format --check .` |
| Format | `uv run ruff format .` |
| Type-check | `uv run mypy src` |

Tests are fixture-backed and make no network requests. An autouse test fixture
blocks real socket connections for every test not marked `live`, so an
accidental live call fails instead of reaching PSX.

## Connect an MCP client

`uv run psx-mcp` speaks MCP over stdio. Example Claude Desktop / Claude Code
configuration for this checkout (use an absolute path). For the published
package, use the `uvx psx-mcp-harness` configuration in
[Install and run](#install-and-run).

```json
{
  "mcpServers": {
    "psx": {
      "command": "uv",
      "args": ["--directory", "/absolute/path/to/psx-mcp-harness", "run", "psx-mcp"]
    }
  }
}
```

## Tool contract

### `get_quote(symbol: str)`

Returns the last-session quote for one PSX ticker. `symbol` is
case-insensitive; surrounding whitespace is ignored.

Every response is a single envelope: `ok`, `quote`, `error`, `meta`. Exactly
one of `quote` and `error` is populated. Errors never contain a defaulted or
fabricated quote.

Successful response (abridged):

```json
{
  "ok": true,
  "quote": {
    "symbol": "OGDC",
    "name": "Oil & Gas Development Company Limited",
    "sector": "OIL & GAS EXPLORATION COMPANIES",
    "price": 310.02,
    "change": -0.33,
    "change_percent": -0.11,
    "open": 310.38,
    "high": 311.55,
    "low": 309.05,
    "volume": 1209498,
    "previous_close": 310.35,
    "data_timestamp": "2026-11-27T16:49:00+05:00"
  },
  "error": null,
  "meta": {
    "source": {
      "name": "PSX Data Portal",
      "url": "https://dps.psx.com.pk/company/OGDC"
    },
    "fetched_at": "2026-11-29T07:00:00Z",
    "data_timestamp": "2026-11-27T16:49:00+05:00",
    "data_age_seconds": 155460,
    "is_stale": true,
    "freshness_note": "Data is more than 1 day old; the market is likely closed or the source is stale.",
    "cache": {
      "status": "miss",
      "age_seconds": 0,
      "ttl_seconds": 120
    },
    "disclaimer": {
      "not_investment_advice": true,
      "data_may_be_delayed": true,
      "text": "Not investment advice. Data may be delayed and is provided for informational purposes only."
    }
  }
}
```

| Field | Meaning |
|---|---|
| `price` | Last traded price (PKR) |
| `change` / `change_percent` | Absolute and percent change from the previous close |
| `open`, `high`, `low` | Session OHLC |
| `volume` | Shares traded |
| `previous_close` | Prior session's closing price |
| `data_timestamp` | When the source says the data is from (Asia/Karachi) |
| `meta.fetched_at` | When this server made the request (UTC) |
| `meta.freshness_note` / `meta.is_stale` | Human note and machine flag describing staleness |
| `meta.cache` | Cache outcome: `status` (`hit`, `miss`, or `stale`), entry age, and TTL |
| `meta.source` | Source name and endpoint |
| `meta.disclaimer` | Not-investment-advice / delayed-data disclosure |

Freshness compares `data_timestamp` with `fetched_at`; a quote older than 15
minutes is flagged stale, and the note explains the likely reason (market
closed or source stale). When an expired cached quote is served during a
source outage, `meta.cache.status` is `stale`, `meta.is_stale` is forced to
`true`, and the note says it was served from cache during a source outage.

Typed error response:

```json
{
  "ok": false,
  "quote": null,
  "error": {
    "kind": "unknown_symbol",
    "message": "Symbol 'NOSUCH' was not found on the PSX Data Portal."
  },
  "meta": {
    "source": {
      "name": "PSX Data Portal",
      "url": "https://dps.psx.com.pk/company/NOSUCH"
    },
    "fetched_at": "2026-11-29T07:00:00Z",
    "data_timestamp": null,
    "disclaimer": {
      "not_investment_advice": true,
      "data_may_be_delayed": true,
      "text": "Not investment advice. Data may be delayed and is provided for informational purposes only."
    }
  }
}
```

| `error.kind` | Cause | Retryable |
|---|---|---|
| `unknown_symbol` | Empty input, 404, a page without a quote block, or a page for another ticker | No — check the ticker |
| `source_unavailable` | Network error, timeout, or 5xx response after the retry budget | Yes — later, or served stale from cache |
| `rate_limited` | The source returned 429 for every attempt in the retry budget | Yes — later, or served stale from cache |
| `robots_denied` | `robots.txt` disallows the path, or could not be retrieved | No — fix access or the source policy |
| `parse_failure` | Page loaded but a required quote field is missing or unparseable | No — source changed; fix the client |

The retry count and backoff outcome are included in the `rate_limited` and
`source_unavailable` messages (for example, "after 3 attempts with exponential
backoff").

### `search_symbol(query: str)`

Resolves a ticker or company name to KSE-100 symbols, offline, from a committed
snapshot of the index. `query` is case-insensitive, and `&`, punctuation, and
extra whitespace are normalized (`Oil and Gas Development` matches
`Oil & Gas Development Company Limited`).

```json
{
  "ok": true,
  "query": "mezan bank",
  "results": [
    {
      "symbol": "MEBL",
      "name": "Meezan Bank Limited",
      "sector": "COMMERCIAL BANKS",
      "match_type": "fuzzy",
      "score": 0.9524
    }
  ],
  "count": 1,
  "error": null,
  "meta": {
    "source": {
      "name": "PSX Data Portal (KSE-100 index snapshot)",
      "url": "https://dps.psx.com.pk/indices/KSE100"
    },
    "fetched_at": "2026-12-01T09:00:00Z",
    "data_timestamp": "2026-11-29T08:05:23Z",
    "data_age_seconds": 176077,
    "is_stale": false,
    "freshness_note": "Symbol index snapshot 2026-11-29 (100 KSE-100 constituents), captured 2026-11-29.",
    "disclaimer": {
      "not_investment_advice": true,
      "data_may_be_delayed": true,
      "text": "Not investment advice. Data may be delayed and is provided for informational purposes only."
    }
  }
}
```

| `match_type` | Meaning | Example |
|---|---|---|
| `exact_ticker` | The query is the ticker | `OGDC` |
| `ticker_prefix` | The ticker starts with the query | `HB` → HBL, HUBC |
| `name_prefix` | The normalised company name starts with the query | `meezan bank` → MEBL |
| `fuzzy` | `difflib` similarity ≥ 0.75 against the name or its suffix-free core | `mezan bank` → MEBL |

Ranking is tier first (`exact_ticker` > `ticker_prefix` > `name_prefix` >
`fuzzy`), then `score` descending, then ticker ascending, so ties are
deterministic. `score` is local to its tier: prefix coverage for prefix
matches, and the similarity ratio for fuzzy matches. At most 10 results are
returned.

An unknown, blank, or gibberish query returns `ok: true` with `results: []`,
`count: 0`, and `error: null` — never a guessed ticker. The snapshot's
`data_timestamp` is its capture date; a snapshot older than 180 days is marked
`is_stale` with a note to refresh it.

### `list_sectors()`

Returns the canonical, sorted PSX sector names accepted by
`get_sector_performance`, with a `count`, taxonomy source and capture timestamp,
freshness note, and disclaimer. It reads the committed taxonomy offline and
makes no network request.

### `get_sector_performance(sector: str)`

Derives a sector's day performance from the KSE-100 constituent table. `sector`
is case-insensitive and folds whitespace and `&`/`AND`, so
`food and personal care products` resolves to `FOOD & PERSONAL CARE PRODUCTS`.
Gainers sort by `CHANGE (%)` descending, losers ascending, with ticker as the
deterministic tie-break. Percentages and index points are rounded to two
decimals. Advancers, decliners, and unchanged use the sign of the raw absolute
`CHANGE`.

```json
{
  "ok": true,
  "performance": {
    "sector": "COMMERCIAL BANKS",
    "constituent_count": 14,
    "advancers": 4,
    "decliners": 10,
    "unchanged": 0,
    "weighted_change_percent": -0.27,
    "weighting_method": "index_weight",
    "contribution_points": -147.26,
    "total_volume": 21752792,
    "index_value": null,
    "index_change": null,
    "index_change_percent": null,
    "index_level_note": "PSX does not publish a per-sector index level. index_value, index_change, and index_change_percent are null rather than estimated from constituent weights.",
    "calculation_note": "Weighted by each constituent's IDX WTG (%); ...",
    "top_gainers": [
      {"symbol": "MCB", "name": "MCB Bank Limited", "price": 405.62, "change": 0.62, "change_percent": 0.15}
    ],
    "top_losers": [
      {"symbol": "BML", "name": "Bank Makramah Limited", "price": 59.04, "change": -0.67, "change_percent": -1.12}
    ]
  },
  "error": null,
  "meta": {
    "source": {
      "name": "PSX Data Portal (KSE-100 constituents)",
      "url": "https://dps.psx.com.pk/indices/KSE100"
    },
    "data_timestamp": null,
    "is_stale": null,
    "cache": {"status": "miss", "age_seconds": 0, "ttl_seconds": 120},
    "disclaimer": {"not_investment_advice": true, "data_may_be_delayed": true}
  }
}
```

PSX no longer serves a usable per-sector index feed, so the tool reports
`index_value`, `index_change`, and `index_change_percent` as `null` with an
explicit note instead of inventing a level. The KSE-100 page does not publish a
data timestamp in the captured response, so `meta.data_timestamp` is `null` and
the freshness note says freshness could not be verified; values reflect the
last trading session. The table is cached under the quote TTL, because its rows
are quote-level data. An unknown sector returns `unknown_sector` and points at
`list_sectors()`; a known sector with no mapped constituents returns
`empty_sector` rather than a zero-filled performance.

### `get_company_financials(symbol: str)`

Returns published and explicitly derived fundamentals from the PSX company
page: EPS TTM (derived only from the latest annual and quarterly EPS rows, with
its calculation in `eps_ttm_basis`), latest quarter and annual EPS with period
labels, P/E (TTM), market cap, shares outstanding, sector, source, timestamp,
cache status, and the disclaimer. Every nullable field that the page does not
publish is `null` with a reason in `missing_fields`; nothing is guessed.

An optional PDF filing can enrich the response. When it is enabled, the
payload carries a `filing` block; when it is disabled, the block is omitted and
the response is exactly the pre-enrichment shape:

```json
{
  "ok": true,
  "financials": {
    "symbol": "OGDC",
    "eps_ttm": 61.04,
    "eps_latest_quarter": 13.6,
    "eps_latest_quarter_label": "Q1 2027",
    "last_dividend": 5.0,
    "market_cap": 1333373822570.0,
    "shares_outstanding": 4300928400,
    "book_value_per_share": 366.81,
    "missing_fields": [
      {"field": "dividend_yield", "reason": "The company page has no structured dividend-yield field."}
    ],
    "filing": {
      "source": {
        "name": "PSX filing (quarterly report)",
        "url": "https://dps.psx.com.pk/download/document/288050.pdf"
      },
      "status": "parsed",
      "period_label": "Q1 2027",
      "period_end": "2026-09-30",
      "fields_used": ["last_dividend", "book_value_per_share"],
      "error": null,
      "notes": ["Cross-check (not overwritten): ..."]
    }
  },
  "error": null,
  "meta": {
    "source": {
      "name": "PSX Data Portal (company financials)",
      "url": "https://dps.psx.com.pk/company/OGDC"
    },
    "cache": {"status": "miss", "age_seconds": 0, "ttl_seconds": 86400}
  }
}
```

#### PDF filing enrichment (opt-in)

The company page has no structured dividend, book-value, or period-end
market-cap field. A registered PSX filing PDF can fill only the fields the page
leaves `null`. Enrichment is **off by default**: PSX serves filing PDFs at about
10 KB/s, so a cold 1.8 MB download takes roughly 3 minutes (measured
2026-11-30). Leaving it off keeps the normal tool latency unchanged.

| Variable | Effect |
|---|---|
| `PSX_MCP_FILING_ENRICHMENT` | `1`/`true`/`yes` enables filing enrichment through the committed registry |
| `PSX_MCP_FILING_LOCAL_DIR` | Reads `<SYMBOL>.pdf` from this directory instead of the registered URL; operator/dev override, also enables enrichment |

The registry at `src/psx_mcp/data/filings.json` maps a symbol to its filing URL,
title, and announcement date. Only `OGDC` is registered for now. A symbol that
is absent from the registry reports `filing.status: "not_indexed"` with a note
and makes no network call. Registered filings are fetched through the same
polite HTTP client but with a document-tuned 300 s total budget and no
transport retries, so a slow PDF cannot stall the server indefinitely while a
normal ~1.8 MB filing still has room to finish. The shared HTML/JSON policy is
unchanged. A successfully parsed filing is cached for the fundamentals TTL
(24 h); failures are not cached.

**Fallback:** a bad filing never fails the tool. If the PDF is corrupt,
inconsistent, or unavailable, the structured financials still return
`ok=true`, with `filing.status` set to `parse_failure` or `source_unavailable`
and the typed error in `filing.error`. The parser and source still raise the
typed `QuoteSourceError` when called directly, so the error is not hidden from
tests or other callers.

**Merge rules:** the company page is primary and a non-null page value is never
overwritten. The filing fills only nulls (`last_dividend`,
`book_value_per_share`, `shares_outstanding`, `market_cap`,
`eps_latest_quarter`, and a Q1-only `eps_ttm` when annual and both quarters
exist). Every field it fills is removed from `missing_fields` and named in
`filing.fields_used`. Non-null disagreements become cross-check notes instead
of overwrites; for example, a live market cap is kept when the period-end prose
figure differs.

#### Known limitations

- The filing registry covers **OGDC only**; every other symbol reports
  `not_indexed`.
- Parsed statements are **unaudited interim** figures, not annual audited
  accounts.
- The period-end market cap is a **prose figure rounded to billions** (about
  four significant figures), not a closing price multiplied by shares.
- Book value per share is **derived** from total equity and **average** shares
  outstanding; it is not a PSX-published value.
- Parsing takes the **first occurrence** of each anchor, so the consolidated
  section later in the same report is ignored.
- Only **text-based PDFs** are supported. Scanned/image PDFs without a text
  layer fail with `parse_failure`; there is no OCR.
- A filing can roll `eps_ttm` forward only for a **Q1** report. The parser
  extracts the current and year-ago quarter, which is enough to replace one
  quarter in the annual figure; later quarters leave a null TTM rather than a
  wrong estimate.
- The parser targets the committed OGDC layout. Other issuers' filings may use
  different anchors and fail as `parse_failure` rather than guess.

## Caching and polite HTTP access

Quote requests pass through an in-memory TTL cache that also acts as an outage
buffer. Identical concurrent requests for the same normalized ticker share one
upstream fetch; different tickers are fetched independently. Errors are never
cached. A successful fetch is stored with its storage time, so a later outage
can serve that value as `meta.cache.status: "stale"` with its true age.

TTLs and HTTP behavior are configurable by constructor argument or environment
variable:

| Variable | Default | Meaning |
|---|---|---|
| `PSX_MCP_QUOTE_TTL_SECONDS` | `120` | Quote cache TTL (1–5 minute band); also used for the KSE-100 sector table |
| `PSX_MCP_FUNDAMENTALS_TTL_SECONDS` | `86400` | Financials and parsed-filing cache TTL (24h) |
| `PSX_MCP_FILING_ENRICHMENT` | unset | `1`/`true`/`yes` enables opt-in PDF filing enrichment |
| `PSX_MCP_FILING_LOCAL_DIR` | unset | Read `<SYMBOL>.pdf` from this directory instead of downloading; also enables enrichment |
| `PSX_MCP_HTTP_MAX_ATTEMPTS` | `3` | Total attempts for 429/5xx and transport failures |
| `PSX_MCP_HTTP_MAX_TRANSPORT_RETRIES` | `1` | Retries for connect/read timeouts and connect errors |
| `PSX_MCP_HTTP_BACKOFF_BASE_SECONDS` | `0.5` | Base delay for exponential backoff |
| `PSX_MCP_HTTP_BACKOFF_MAX_SECONDS` | `8.0` | Maximum un-jittered delay |
| `PSX_MCP_HTTP_TIMEOUT_SECONDS` | `20.0` | Per-request timeout |
| `PSX_MCP_HTTP_TOTAL_TIMEOUT_SECONDS` | `45.0` | Overall budget for one `get` call, including robots and retries |

Blank or unset variables use the default; invalid or negative values fail
startup with `ValueError`.

Retries apply to HTTP 429/5xx responses and transient transport failures
(connect/read timeouts and connect errors). The delay before retry `n`
(1-based) is:

```text
min(base * 2**(n - 1), cap) * jitter()
```

where `jitter()` is a fresh factor in `[0, 1]` (full jitter). With the defaults,
the first two retry delays are at most 0.5 s and 1.0 s. Transport failures get
one retry by default, and a 45 s per-call deadline caps the robots preflight
plus all retries, so a cold page cannot stall far beyond ~45 s before returning
`source_unavailable`. A 429 that persists for the whole budget returns
`rate_limited`; a persistent 5xx returns `source_unavailable`.

Each `PoliteHttpClient` lazily creates one `httpx.AsyncClient` and reuses it
with keep-alive for every request, so the 1–3 s TLS handshake is paid once per
process rather than once per quote. The server closes that client from its
FastMCP lifespan on shutdown; tests and other owners can call `aclose()`
directly.

Before the first scrape, the client fetches `robots.txt` once per client
instance (one client serves a server process) and caches the decision,
including a 4xx allow result:

- HTTP 4xx (including PSX's live 404) means "allow all" under RFC 9309.
- A successful `text/plain` response is parsed; disallowed paths return
  `robots_denied` without fetching the page.
- A 2xx response with another content type (for example, an HTML error page) is
  not parsed as rules, so it allows access.
- A 5xx or network failure for `robots.txt` is retried within the same bounded
  budget, then refuses to scrape with `robots_denied` rather than assuming
  permission.

All requests send the identifying `psx-mcp/1.0` user agent.

## Data source

Quotes come from the PSX Data Portal's server-rendered company page,
`https://dps.psx.com.pk/company/<SYMBOL>`, treated as unofficial and unstable.
The portal's historical JSON endpoints (`/market-watch`, `/symbols`,
`/timeseries/...`) return 404 as of 2026-11-29, so the client parses the HTML
quote block instead. All selectors and raw markup are confined to
`src/psx_mcp/sources/psx_portal.py`; politeness (robots, retries, user agent)
lives in `src/psx_mcp/sources/http.py`; the tool layer only sees validated
domain models. PSX publishes a legal notice restricting unauthorised
dissemination and commercial use of market data. The maintainer has accepted the
risk for a public portfolio deployment with live data; the decision, attribution
requirements, rate limits, and open-source-list rules are recorded in
[`docs/source-policy.md`](docs/source-policy.md).

Symbol search reads `src/psx_mcp/data/kse100.json`, a committed KSE-100
snapshot (100 constituents, version 2026-11-29) loaded through
`importlib.resources`, so no network call is made at search time. Sector
performance parses the live KSE-100 constituents table in
`src/psx_mcp/sources/kse100.py` and maps each row to its sector through that
same committed dataset, so the taxonomy and the symbol index share one source
of truth. Refresh it with `uv run python scripts/capture_kse100.py`; see
`fixtures/README.md` for provenance and the sector-capture policy.

The live suite uses a second PSX surface for cross-checking:
`src/psx_mcp/sources/market_summary.py` parses
`https://www.psx.com.pk/market-summary/`, whose sector rows carry a `data-srip`
attribute. It is used only for the drift check, never as a default quote source
or bulk mirror. See [`docs/live-suite.md`](docs/live-suite.md).

## Tests and fixtures

`tests/` exercises the tools through FastMCP's in-process client, so schemas and
metadata are asserted on the real wire payload. Quote HTTP responses are
replayed with `respx` from a captured company page at
`fixtures/psx_portal/company_OGDC.html`. `tests/test_cache.py` covers cache
hit/miss/expiry, stale-serve, coalescing, and per-symbol concurrency;
`tests/test_http.py` covers robots allow/deny/unavailable, exact backoff
delays under injected sleep and jitter, retry exhaustion, transport-error
recovery, keep-alive client reuse and shutdown, and the stale-serve path after
a 429. Symbol search is tested against the committed index itself,
including exact, prefix, fuzzy, typo, unknown, and tie-breaking cases. Sector
performance is replayed from `fixtures/psx_portal/kse100.html` and checked for
schema, aggregate counts, weighted change, mover ordering, unknown and empty
sectors, table caching, and stale-serve on outage. PDF filing parsing
(`tests/test_pdf_filing.py`) runs offline against the real 64-page OGDC report
in `fixtures/psx_filings/`: it asserts the EPS, dividend, market cap, equity,
share count, and derived book value; corrupt, truncated, and arithmetically
inconsistent PDFs return `parse_failure` with no partial object; an optional
field that is missing stays `null` with a reason; registry misses return
`not_indexed` without a network call; merge rules preserve page values and
remove filled `missing_fields`; a bad filing falls back gracefully; filing
parsing is cached for 24 h; and the HTTP path is replayed with `respx`. See
`fixtures/README.md` for URLs, capture dates, and selector maps.

### Reliability harness

`tests/test_reliability.py` is the fixture-backed reliability suite. It drives
every implemented tool — `get_quote`, `search_symbol`, `list_sectors`,
`get_sector_performance`, and `get_company_financials` — through the real
FastMCP client and the real source parsers over the committed OGDC page and
KSE-100 table. The filing parser has its own offline suite in
`tests/test_pdf_filing.py`. Each reliability case is marked with a stable id,
its tool, and a description, and is validated by the shared payload validators
in `src/psx_mcp/harness/validators/`:

- **Schema** — required keys and types in the serialized `structured_content`,
  plus the success/error envelope, source metadata, timestamp, and disclaimer.
- **Sanity** — price and OHLC bounds, volume, P/E plausibility (0–500), market
  cap and share counts, sector aggregate bounds, and search result limits.
- **Consistency** — change and percent-change arithmetic, exact-ticker ranking,
  canonical sector names, sector count sums and mover ordering, null index
  levels with a note, and a reason for every null financial field.
- **Coverage** — `assert_coverage(passed, total, minimum)` returns the rate and
  fails below the threshold; all 100 KSE-100 tickers must resolve to themselves.

The live suite has its own scoring helpers and thresholds; it does not reuse the
fixture validators. Run the fixture suite with:

```bash
uv run pytest -m reliability
```

Record a run to the committed history with:

```bash
uv run pytest -m reliability --reliability-results results/reliability/history.json
```

CI records the same run through `PSX_RELIABILITY_RESULTS`, which is equivalent
when a conftest-declared CLI option is unavailable during early argument
parsing.

Results are appended to `results/reliability/history.json` (newest last,
capped at 50 runs) with mode, environment, per-case detail, and pass rate. The
dashboard consumes only that file; see `results/README.md` for the schema and
CI behavior. The default suite excludes `live`-marked tests and blocks real
sockets for everything it runs, so the fixture suite is provably offline.

### Tool-use eval

`evals/prompts.yaml` holds ten natural-language prompts with the tool and
arguments each should produce. `uv run psx-eval` loads them, reads the server's
real tool schemas through an in-memory FastMCP client, forces a Gemini tool call
(`gemini-3.5-flash-lite` by default; `gemini-3.1-flash-lite` remains
selectable), scores wrong-tool, missing-arg, and
mismatched-value failures separately, and appends a run to
`results/eval/history.json` (schema v1, harness `eval`, 50-run cap). The eval
never calls a data tool, so it does not touch PSX.

```bash
export GEMINI_API_KEY="..."   # never commit this
uv run psx-eval --results results/eval/history.json
```

The request budget defaults to 10 (`PSX_GEMINI_MAX_REQUESTS_PER_RUN`) and the
runner refuses to start above it. The v1.0 release run measured **9/10 (90%)**,
meeting the 0.9 gate; the `quote.mcb` wrong-tool selection remains visible in
the history. `.github/workflows/eval.yml` runs once per day and skips cleanly
when the `GEMINI_API_KEY` secret is absent. See [`docs/eval.md`](docs/eval.md)
for the prompt set, scoring rules, results schema, and the AI Studio quota
caveat.

### Live suite

`tests/live/` is the scheduled, real-source suite. It is marked `live`, excluded
from the default run, and never runs on pull requests. It checks:

- **KSE-100 coverage** — every committed symbol must produce a parsed quote;
  the default minimum is 95% of the 100-symbol universe.
- **Cross-source drift** — the Data Portal company page is compared with the
  PSX main-site market summary over 10 liquid symbols. The allowed difference
  is `max(Rs 0.50, 1%)`.
- **Large-cap financials** — EPS, P/E (0–500), and market cap must stay
  plausible for `OGDC`, `LUCK`, `MCB`, `ENGRO`, and `FFC`.
- **Sector sanity** — the live KSE-100 table must have 100 rows, weights must
  sum to 100% ± 0.5, and each sector's weighted change must stay within ±15%
  with no fabricated index level.

A full run is about 107 sequential requests. The v1.0 release run on
2026-12-03 covered **100/100** KSE-100 symbols (100.0%) in 2 m 58 s with
cross-source drift 10/10. Results go to a separate `results/live/history.json`
(schema v1, 50-run cap, `"harness": "live"`), so live and fixture pass rates are
never mixed.
`.github/workflows/live.yml` runs weekdays after the session and on manual
dispatch, with a 45-minute timeout; failures stay in the live workflow and do
not take down unit CI. See [`docs/live-suite.md`](docs/live-suite.md) for the
tolerances, environment variables, and request budget.

## Known limitations

- **Scraped, unofficial, and delayed data.** There is no official PSX public
  API and no data license. Quotes come from the server-rendered PSX Data Portal
  company page and are delayed by about 5 minutes. Responses can break when PSX
  changes markup. PSX's legal notice prohibits unlicensed dissemination and
  commercial use; the maintainer accepted that risk for this public portfolio
  project. Read [`docs/source-policy.md`](docs/source-policy.md) before relying
  on or redeploying the data.
- **PDF financials are the most fragile surface.** Filing enrichment is opt-in,
  covers only `OGDC`, parses text-based PDFs only (no OCR), reads the first
  matching statement anchors, and can roll TTM EPS forward only for a Q1
  report. The structured company page remains primary and a bad filing never
  fails the tool.
- **Free-tier hosting is a demo, not an SLA.** Render's free tier sleeps after
  15 minutes without traffic and takes about a minute to wake, so the first
  request after idle can time out. There is no uptime or latency guarantee.
- **The public agent has no authentication or per-user rate limiting yet.** The
  hosted `/api/agent` route relies on Gemini quota and the MCP host's limits.
  Add auth or a gateway before exposing it beyond a portfolio demo.
- **Several release gates are external.** The PyPI project
  `psx-mcp-harness` currently returns 404 from its JSON API, no trusted
  publisher/environment is configured, and no Render/Vercel credentials are
  available in this repository. The live suite and Gemini eval need real credentials. These are
  release-owner actions, not code failures; see
  [`docs/release.md`](docs/release.md).
- **Coverage is bounded by the committed KSE-100 snapshot.** `search_symbol`
  and the sector map read `src/psx_mcp/data/kse100.json`; symbols outside the
  snapshot are not resolvable until it is refreshed. The live suite's coverage
  gate is 95%, with full-coverage exceptions reported per run.

## Milestones

The project was delivered incrementally from v0.1 (quote + search + fixture
suite) through v0.2 (sectors + live checks), v0.3 (financials + eval), v0.4
(packaging + Docker + HTTP), v0.5 (dashboard + PSX Agent), and v0.6 (Playwright
E2E), to v1.0 (hardened caching, full coverage target, finalized install and
release docs). [`docs/roadmap.md`](docs/roadmap.md) records the scope and
evidence for each milestone, plus the deferred stretch tools
(`get_historical_prices`, `get_index_summary`, `get_announcements`).

## Release

v1.0.0 is the current release version across the Python package, `uv.lock`, the
dashboard, and the agent client identity. [`docs/release.md`](docs/release.md)
holds the repeatable checklist, the exact offline commands and their results,
and the external PyPI/Render/Vercel/live/eval gates. The `v1.0.0` tag and GitHub
release are created only after the checklist is green and the maintainer
approves the release action; this repository does not claim a hosted deployment
or a PyPI publication that has not happened. See
[`CHANGELOG.md`](CHANGELOG.md) for the v1.0.0 summary.
