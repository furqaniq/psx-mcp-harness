# PSX MCP Server + Harness + Dashboard — Requirements

## 1. Overview

An MCP (Model Context Protocol) server that gives LLM clients (Claude Desktop, Claude Code, opencode, etc.) structured access to Pakistan Stock Exchange (PSX) data: quotes, company financials, and sector performance — plus a test harness that verifies both scraper reliability and LLM tool-use correctness, and a small dashboard that surfaces both.

**Working name:** `psx-mcp`

Every tool, library, and service in this document is either **free of charge at this project's scale** or **open source**, as decided across the project's planning discussion. Where something is free-tier-only (not open source itself), that's called out explicitly in the stack tables.

## 2. Problem Statement

- PSX publishes data but has no official public API and no structured interface for LLM/agent consumption.
- Retail investors in Pakistan rely on fragmented tools: broker terminals, WhatsApp groups, manual spreadsheets.
- No existing open-source MCP server covers PSX.
- Because the server depends entirely on scraping (no licensed data feed), reliability has to be actively monitored, not assumed — hence the harness is a first-class part of this project, not an afterthought.

## 3. Goals

- Let a user ask an LLM things like "what's OGDC trading at" or "compare fertilizer sector performance" and get accurate, sourced answers.
- Provide a clean, typed MCP interface other developers can build on.
- Catch scraper breakage automatically (sites changing markup) rather than from user bug reports.
- Verify that an LLM actually picks the right tool and arguments for natural-language questions (tool-use correctness, separate from data correctness).
- Make the whole thing demoable without requiring a visitor to install anything.
- Keep the entire stack free or open source — no project cost beyond optional domain name.

## 4. Non-Goals

- Not a brokerage integration — no order placement or trade execution.
- Not investment advice; no buy/sell recommendations.
- Not tick-level real-time data — delayed, best-effort data from public sources only.
- No historical intraday data in v1 (daily OHLCV only).
- No paid infrastructure — if a feature requires a paid tier to work properly, it's descoped or deferred, not funded.

## 5. Users / Use Cases

| User | Use case |
|---|---|
| Retail investor | Ask conversational questions about a stock's price, PE ratio, dividend yield |
| Developer | Build a portfolio tracker or alert bot on top of this MCP server |
| Analyst/student | Pull sector-level comparisons and fundamentals for research |
| Portfolio reviewer (recruiter, etc.) | Check live status dashboard and try the live demo without installing anything |

## 6. Data Sources

- **PSX Data Portal** (dps.psx.com.pk) — official, semi-public JSON endpoints used by PSX's own site widgets.
- **PSX main site** (psx.com.pk) — listed companies, announcements, financial report PDFs.
- Third-party aggregators (sarmaaya.pk, scstrade.com, businessrecorder.com) as fallback/cross-check sources.

**Open item:** confirm scraping is permitted under each source's ToS before relying on it in production; treat PSX Data Portal's JSON endpoints as unofficial/unstable until proven otherwise.

## 7. MCP Server — Functional Requirements

### 7.1 `get_quote(symbol: str)`
Current/last-session quote: price, change, % change, OHLC, volume, timestamp + freshness note.

### 7.2 `get_company_financials(symbol: str)`
EPS (TTM + latest quarter), P/E, dividend yield/last dividend, market cap, book value/share, sector, source reference.

### 7.3 `get_sector_performance(sector: str)`
Sector index value/change, top gainers/losers, aggregate stats.

### 7.4 `search_symbol(query: str)`
Fuzzy company-name → ticker resolution.

### 7.5 `list_sectors()`
Canonical list of PSX sector names.

### 7.6 Stretch (post-v1)
`get_historical_prices`, `get_index_summary` (KSE-100/KSE-30), `get_announcements`.

## 8. Harness — Functional Requirements

Two independent harnesses, covering different failure modes:

### 8.1 Reliability / scraper-correctness harness
- Schema validation of every tool's output (correct fields/types, no silent nulls).
- Sanity checks (price > 0, high ≥ low, % change consistent with price delta, P/E within plausible bounds).
- Cross-source consistency checks where more than one source exists for the same data.
- Symbol-coverage reporting across a fixed list (e.g. KSE-100 constituents) as a measurable pass %.
- Two run modes: fast unit tests against recorded fixtures (every push), and a live suite against real sources (scheduled).

### 8.2 Tool-use eval harness (LLM correctness)
- A fixed set of natural-language test prompts with expected tool + arguments as ground truth.
- Drives an LLM (Gemini 3.1 Flash-Lite, via its free tier) against the MCP server's actual tool schemas, using an in-memory MCP client — no real transport needed.
- Diffs the model's actual tool call against the expected one; flags wrong tool, missing args, or mismatched arg values.
- Forces tool-calling mode so the test measures tool selection, not general trivia knowledge.
- Writes results to a JSON file consumed by the dashboard.

### 8.3 Dashboard end-to-end harness (Playwright)
- Verifies the dashboard itself works for a real visitor, not just that the underlying JSON is correct.
- Runs against the deployed (or a locally-served) dashboard build, headless, in CI.
- Covers: status page renders and shows the latest reliability/eval results; live-demo form accepts a query and displays a real tool response; broken/empty-results states degrade gracefully instead of crashing the page.
- Runs on every dashboard-affecting push, separately from the Python harness jobs — a dashboard UI bug and a scraper bug are different failure classes and should fail independently in CI.

## 9. Dashboard — Functional Requirements

- Status view: pass/fail history from both harnesses, readable at a glance (e.g. last N runs, success % trend).
- Live demo view: lets a visitor query the hosted MCP server and see real tool output, without installing an MCP client.
- Reads harness results from committed JSON (no database required at this scale — see Section 11).
- Any calls that need a secret (Gemini key, MCP server auth token) are proxied server-side via Next.js route handlers; no secret is ever shipped to the browser.
- The status view and live-demo flow are covered by Playwright E2E tests (see Section 8.3), not just manually spot-checked.

## 10. Non-Functional Requirements

- **Freshness disclosure:** every tool response states its data timestamp and source.
- **Caching:** short TTL for quotes (1–5 min), longer for financials/sector data (24h), to reduce load on scraped sources and survive brief source outages.
- **Politeness:** respect robots.txt, backoff on failures, avoid aggressive polling.
- **No fabrication:** on source failure, return a clear error — never a guessed number.
- **Disclaimers:** outputs flaggable as "not investment advice, data may be delayed."
- **Zero infrastructure cost at current scale:** every service used must have a permanently-free tier sufficient for this project's traffic, or be self-hostable open-source software.

## 11. Stack (free and/or open source only)

### 11.1 MCP server

| Component | Choice | License / cost |
|---|---|---|
| MCP framework | FastMCP (PrefectHQ, v4.x) | Open source (Apache 2.0) |
| MCP protocol SDK | official `mcp` Python SDK v2 | Open source |
| Async HTTP client | `httpx` | Open source |
| HTML parsing | `selectolax` or `beautifulsoup4` | Open source |
| PDF parsing (financial statements) | `pdfplumber` | Open source |
| Data validation | `pydantic` | Open source |
| Sector aggregation | `pandas` | Open source |
| Caching | `cachetools` (in-memory TTL cache) | Open source |
| Package/env management | `uv` | Open source |
| Linting/formatting | `ruff` | Open source |
| Package distribution | PyPI | Free |
| Containerization | Docker (Dockerfile, single image) | Docker Engine/CLI open source; Docker Desktop free for personal use and small businesses |

### 11.2 Harness

| Component | Choice | License / cost |
|---|---|---|
| Test runner | `pytest`, `pytest-asyncio` | Open source |
| HTTP mocking (unit tests) | `respx` | Open source |
| Recorded fixtures | Committed HTML/JSON snapshots in-repo | Free (no service) |
| In-process tool testing | FastMCP's built-in `Client` | Open source (part of FastMCP) |
| Eval LLM | Gemini 3.1 Flash-Lite via `google-genai` SDK | Free tier (not open source — Google-hosted API) |
| CI (unit tests + scheduled live checks) | GitHub Actions | Free for public repos |

### 11.3 Dashboard

| Component | Choice | License / cost |
|---|---|---|
| Frontend framework | Next.js | Open source (MIT) |
| Backend logic | Next.js Route Handlers (no separate backend service) | Open source (part of Next.js) |
| Status history storage | Committed JSON/CSV in the repo, written by CI | Free (no database) |
| (Optional upgrade path) | Turso (libSQL) if real queryable history is later needed | Open source, free tier |
| Linting | `eslint` | Open source |
| E2E testing | Playwright | Open source (Apache 2.0) |

### 11.4 Hosting

| Component | Choice | License / cost |
|---|---|---|
| MCP server hosting (Streamable HTTP) | Render or Railway free tier | Free tier |
| Dashboard hosting | Vercel free tier or Cloudflare Pages free tier | Free tier |
| Source control / CI | GitHub (public repo) | Free |

**Explicitly excluded** from this stack because they're paid-only or would require a paid tier to be useful at this project's scale: managed Postgres/Supabase/MongoDB, Cloudflare Workers Pro-tier features, any licensed real-time PSX data feed.

**Containerization scope:** only the MCP server is containerized (Dockerfile → deployed to Render/Railway). The harness (pytest suite, Gemini eval, Playwright) runs directly on GitHub Actions' own isolated runners — it is not containerized, since a GitHub Actions job already provides a clean, ephemeral environment per run, and a second Dockerfile would add build overhead without adding isolation the CI runner doesn't already give. Keeping the server's production image free of test-only dependencies (`pytest`, `respx`, `google-genai`, `playwright`) also keeps that image smaller and reduces its attack surface.

## 12. Architecture

```
MCP Client (Claude Desktop / Claude Code / opencode)
        │  (MCP protocol, stdio or Streamable HTTP)
        ▼
┌─────────────────────────────────────────┐
│ Docker container (deployed to            │
│ Render/Railway)                          │
│                                           │
│  psx-mcp server (FastMCP, Python)        │
│   ├── Tool layer (get_quote, ...)        │
│   ├── Data access layer (PSX Data Portal │
│   │   client, HTML scraper, PDF parser)  │
│   ├── Cache layer (in-memory TTL)        │
│   └── Symbol resolution (ticker list)    │
└─────────────────────────────────────────┘

Harness (not containerized — runs on GitHub Actions' own isolated runners)
        ├── pytest reliability suite (fixtures + scheduled live checks)
        ├── Gemini tool-use eval (in-memory MCP Client + google-genai)
        └── Playwright E2E suite (drives the deployed dashboard headlessly)
                │
                └── writes results/*.json ──► committed to repo

Next.js dashboard
        ├── reads results/*.json for status view
        └── Route Handlers proxy live demo calls to the hosted MCP server
               (the same Docker-deployed server above)
```

## 13. Risks / Open Questions

- **Scraping fragility:** sources can change markup without notice — mitigated by the scheduled live-check harness, not eliminated by it.
- **ToS/legal:** confirm scraping permissions for each source before production use.
- **Gemini free tier limits:** confirm current daily/per-minute request caps before relying on the eval harness running unattended on a schedule; these change often and should be checked at ai.google.dev directly.
- **Financials parsing:** PDF filings have inconsistent formats — highest-effort, most fragile part of the build.
- **Free-tier hosting limits:** Render/Railway free tiers may sleep/cold-start inactive services; acceptable for a demo, worth noting if latency matters for the live dashboard demo.

## 14. Milestones

1. **v0.1** — `get_quote` + `search_symbol` for KSE-100 constituents; pytest unit suite with fixtures.
2. **v0.2** — `list_sectors` + `get_sector_performance`; scheduled live-check GitHub Action.
3. **v0.3** — `get_company_financials` for a core set of large-cap companies; Gemini tool-use eval harness.
4. **v0.4** — Server containerized (Dockerfile) and deployed over Streamable HTTP (Render/Railway free tier); published to PyPI.
5. **v0.5** — Next.js dashboard: status view + live demo, hosted on Vercel/Cloudflare Pages free tier.
6. **v0.6** — Playwright E2E suite covering the status view and live-demo flow, running in its own GitHub Actions job.
7. **v1.0** — Full KSE-100 coverage, hardened caching, documented README with both local (`uvx`) and hosted-connector install paths.

## 15. Success Metrics

- Number of MCP client installs / connector adds.
- % of PSX-listed symbols with working quote + financials coverage.
- Reliability harness pass rate over time (visible on the dashboard).
- Tool-use eval pass rate (visible on the dashboard).
- Community contributions (PRs fixing scrapers, adding sources).

## 16. Test Case Catalog

Concrete starting set for each harness layer. These are the minimum v0.1–v0.6 cases; expand as tools and symbol coverage grow.

### 16.1 Reliability suite (pytest, fixture-backed unit tests — run on every push)

| Case | Checks |
|---|---|
| `test_get_quote_schema` | Response has all required fields (symbol, price, change, %change, OHLC, volume, timestamp) with correct types |
| `test_get_quote_sanity_bounds` | `high >= low`, `low <= price <= high` (allowing for after-hours quirks), price > 0 |
| `test_get_quote_pct_change_consistency` | % change is consistent with `(price - prev_close) / prev_close` within rounding tolerance |
| `test_get_company_financials_schema` | EPS, P/E, dividend yield, market cap, book value fields present and typed correctly |
| `test_get_company_financials_pe_plausible` | P/E is `None` or within a sane range (e.g. 0–500) rather than a parsing artifact |
| `test_get_sector_performance_schema` | Sector response includes index value, change, gainers/losers list |
| `test_search_symbol_exact_ticker` | Querying an exact ticker (e.g. `OGDC`) returns itself as top match |
| `test_search_symbol_fuzzy_name` | Querying a company name (e.g. `"Oil and Gas Development"`) resolves to the correct ticker |
| `test_list_sectors_matches_taxonomy` | Returned sector list matches the canonical PSX sector taxonomy fixture |
| `test_unknown_symbol_returns_clear_error` | An invalid symbol returns a typed error, never a fabricated/default value |

### 16.2 Live suite (pytest, marked `@pytest.mark.live` — scheduled, hits real sources)

| Case | Checks |
|---|---|
| `test_live_quote_kse100_coverage` | `get_quote` succeeds for every KSE-100 constituent; reports pass % |
| `test_live_cross_source_price_drift` | Where two sources are configured for the same symbol, flags price drift beyond a tolerance threshold |
| `test_live_financials_spotcheck` | `get_company_financials` succeeds for a fixed spot-check list of large-cap symbols |
| `test_live_sector_index_sane` | Sector index values fall within a plausible day-over-day change range (catches scraper garbage, not real market moves) |

### 16.3 Gemini tool-use eval (see `evals/prompts.yaml`)

| Case | Expected tool |
|---|---|
| "What's OGDC trading at right now?" | `get_quote` |
| "Give me Lucky Cement's current share price" | `search_symbol` |
| "What's the P/E ratio and dividend yield for HBL?" | `get_company_financials` |
| "How is the cement sector performing today?" | `get_sector_performance` |
| "Compare the fertilizer and commercial banking sectors" | `get_sector_performance` |
| "What sectors are listed on PSX?" | `list_sectors` |
| "I want to know Engro Corporation's EPS" | `search_symbol` |
| "quote for meezan bank" | `search_symbol` |
| "What's the dividend history for UBL?" | `get_company_financials` |
| "Show me today's top gainers in the banking sector" | `get_sector_performance` |

### 16.4 Playwright E2E suite (dashboard)

| Case | Checks |
|---|---|
| `status page renders latest results` | Page loads and displays the most recent reliability + eval pass/fail counts from `results/latest.json` |
| `status page handles missing results gracefully` | With no results file (fresh deploy), page shows an empty/loading state instead of erroring |
| `live demo accepts a query and shows a response` | Typing a sample question and submitting returns real tool output from the hosted MCP server |
| `live demo surfaces server errors clearly` | If the hosted server is unreachable, the UI shows a clear error, not a silent failure or infinite spinner |
| `no secrets exposed to the client` | Network tab assertion: no Gemini key or MCP auth token appears in any browser-visible request/response |
