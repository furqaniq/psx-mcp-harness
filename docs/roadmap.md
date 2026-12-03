# Roadmap and milestones

The project follows the PRD's incremental path: each milestone is demoable and
carries its own evidence. Versions here are milestones, not PyPI releases; the
first release version is **1.0.0**.

## Delivered milestones

| Milestone | Scope | Evidence |
|---|---|---|
| **v0.1** | Project skeleton, `get_quote`, `search_symbol`, typed errors, freshness/source/disclaimer metadata, TTL cache with stale-serve and coalescing, polite HTTP with `robots.txt` and backoff, fixture-backed unit tests | Issues [001](https://github.com/furqaniq/psx-mcp-harness/blob/main/issues/001-bootstrap-get-quote.md), [002](https://github.com/furqaniq/psx-mcp-harness/blob/main/issues/002-symbol-resolution-search.md), [003](https://github.com/furqaniq/psx-mcp-harness/blob/main/issues/003-polite-data-access-cache.md); `tests/test_get_quote.py`, `tests/test_search_symbol.py`, `tests/test_cache.py`, `tests/test_http.py`; commits `2921e50`, `fee1450`, `aaada6f` |
| **v0.2** | Canonical sector taxonomy, `list_sectors`, KSE-100-derived `get_sector_performance`, shared reliability validators/results JSON, scheduled live suite, recorded source/ToS/quota decision | Issues [004](https://github.com/furqaniq/psx-mcp-harness/blob/main/issues/004-sector-taxonomy-list-sectors.md), [005](https://github.com/furqaniq/psx-mcp-harness/blob/main/issues/005-sector-performance.md), [008](https://github.com/furqaniq/psx-mcp-harness/blob/main/issues/008-reliability-harness-results-json.md), [009](https://github.com/furqaniq/psx-mcp-harness/blob/main/issues/009-live-scheduled-suite.md), [010](https://github.com/furqaniq/psx-mcp-harness/blob/main/issues/010-source-tos-quota-gate.md); [source policy](source-policy.md), [live suite](live-suite.md); commits `3b75ab1`, `33558b4`, `1531d0c`, `d67694a`, `1d7eae5` |
| **v0.3** | `get_company_financials` with derived TTM EPS and typed nulls; opt-in PDF filing enrichment with graceful fallback; Gemini tool-use eval with 10 ground-truth prompts | Issues [006](https://github.com/furqaniq/psx-mcp-harness/blob/main/issues/006-company-financials.md), [007](https://github.com/furqaniq/psx-mcp-harness/blob/main/issues/007-pdf-financial-parser.md), [011](https://github.com/furqaniq/psx-mcp-harness/blob/main/issues/011-tool-use-eval-harness.md); [eval docs](eval.md); commits `1927542`, `684bce1`, `34826f1` |
| **v0.4** | PyPI-ready wheel/sdist, `uvx` install path, `psx-eval` extra, Docker image, Streamable HTTP at `/mcp`, `/health` and `/ready`, Render Blueprint | Issues [012](https://github.com/furqaniq/psx-mcp-harness/blob/main/issues/012-pypi-packaging-uvx.md), [013](https://github.com/furqaniq/psx-mcp-harness/blob/main/issues/013-docker-streamable-http-deploy.md); [packaging](packaging.md), [deployment](deployment.md); commits `8be03a0`, `bcd6700` |
| **v0.5** | Next.js status dashboard from committed histories; PSX Agent multi-turn chat with surfaced tool calls and server-side Gemini/MCP proxy | Issues [014](https://github.com/furqaniq/psx-mcp-harness/blob/main/issues/014-nextjs-status-dashboard.md), [015](https://github.com/furqaniq/psx-mcp-harness/blob/main/issues/015-psx-agent-chat-proxy.md); [agent docs](agent.md), [`dashboard/README.md`](../dashboard/README.md); commits `dd228ad`, `d8934e9` |
| **v0.6** | Playwright E2E against two production builds: status/empty states, agent conversation contract, no-secrets network assertion, independent CI job | Issue [016](https://github.com/furqaniq/psx-mcp-harness/blob/main/issues/016-playwright-e2e-ci.md); [E2E docs](e2e.md), `.github/workflows/e2e.yml`; commit `9f9d9f1`; 8 specs green |
| **v1.0** | Hardened repeated/concurrent cache and backoff verification; version 1.0.0 across package, lockfile, dashboard, and agent identity; architecture/roadmap/release/changelog docs; finalized install paths and known limitations; full release checklist | Issue [017](https://github.com/furqaniq/psx-mcp-harness/blob/main/issues/017-v1-hardening-release.md); [`tests/test_hardening.py`](../tests/test_hardening.py), [architecture](architecture.md), [release checklist](release.md), [changelog](../CHANGELOG.md) |

### Recorded coverage and harness results

- The v1.0 release live run on 2026-12-03 covered **100/100 KSE-100 symbols**
  (**100.0%**) in 2 m 58 s, with cross-source drift 10/10 and 4/4 live cases.
  `results/live/history.json` records the run; the live CI gate remains 95% so a
  transient page failure does not hide a systemic break.
- The fixture reliability suite has **17 committed cases** and the checked-in
  history's latest run is 17/17.
- The v1.0 release eval measured **9/10 (90%)**, meeting the 0.9 gate;
  `quote.mcb` selected `search_symbol` instead of `get_quote` and remains
  visible in the history rather than being hidden.
- The Playwright suite has **8 specs** (status, empty state, agent conversation,
  no secrets).

## Deferred stretch tools

These were designed for but are deliberately outside v1.0:

| Tool | Why deferred |
|---|---|
| `get_historical_prices` | Requires a stable daily OHLCV source; the portal's historical JSON endpoints return 404 and bulk scraping would exceed the accepted-rate posture |
| `get_index_summary` | PSX publishes index levels, but a clean per-index contract and polite refresh path were not part of the delivered tool set; sector views already derive from the KSE-100 table |
| `get_announcements` | Requires a separate main-site scraper and a stable document index; the filing registry currently covers one symbol only |

Adding any of these needs a source decision in
[`source-policy.md`](source-policy.md) before implementation.

## v1.0 known gaps

- **No PyPI publication.** `https://pypi.org/project/psx-mcp-harness/` returns
  404 and no trusted publisher/environment exists. The wheel and sdist build and
  verify locally; `uvx psx-mcp-harness==1.0.0` will not resolve until the
  release owner creates the project and publishes.
- **No hosted deployment is claimed.** The Render Blueprint, Docker image, and
  Streamable HTTP path are verified locally/CI; applying Render and Vercel
  requires maintainer credentials that this repository does not have.
- **Live and eval release runs need credentials.** The live suite needs network
  access to PSX; the eval needs `GEMINI_API_KEY` and the AI Studio quota review.
- **The public server and agent have no auth or per-user rate limiting.** Add a
  gateway before exposing them beyond a portfolio demo.
- **Coverage is the KSE-100 universe, not every PSX symbol.** The committed
  snapshot must be refreshed with `scripts/capture_kse100.py`; the live gate is
  95%, and exceptions are reported per run.
- **PDF enrichment is OGDC-only and Q1-only for TTM roll-forward.** Scanned
  PDFs are unsupported and later-quarter TTM remains `null` rather than
  guessed.
- **No persistent history, database, or cross-session agent memory.** Results
  are committed JSON; the chat transcript is in-memory per page session.
- **Free-tier cold starts are accepted.** There is no uptime or latency SLA.
