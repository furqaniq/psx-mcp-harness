# Development Spine

Project: psx-mcp
Repo: https://github.com/furqaniq/psx-mcp-harness
Owner: furqaniq
Visibility: public
Default branch: main
Last updated: 2026-12-02
Mode: normal

## Commands

| Purpose | Command |
|---|---|
| Unit/integration tests | `uv run pytest` (fixture-backed, no network) |
| Reliability harness | `uv run pytest -m reliability --reliability-results results/reliability/history.json` |
| Lint/format | `uv run ruff check .` and `uv run ruff format --check .` |
| Typecheck/build | `uv run mypy src` |
| E2E | not applicable until issue 016 (Playwright, dashboard) |
| Dev server | `uv run psx-mcp` (stdio MCP server) |

Commands are established by issue 001 and must stay accurate; update this table when a command changes.

## Issue progress

| # | Issue file | Title | Status | Tests | Commit | Notes |
|---|---|---|---|---|---|---|
| 001 | `issues/001-bootstrap-get-quote.md` | Bootstrap project and `get_quote` vertical slice | done | `uv run pytest` — 13 passed | `2921e50` | HTML source client; live OGDC quote verified 2026-11-29 |
| 002 | `issues/002-symbol-resolution-search.md` | Symbol index and `search_symbol` | done | `uv run pytest` — 38 passed | `fee1450` | 100 KSE-100 rows, 100 sectors captured; offline index |
| 003 | `issues/003-polite-data-access-cache.md` | TTL cache and polite HTTP | done | `uv run pytest` — 72 passed | `aaada6f` | 2 min quote TTL, stale-serve, coalescing, robots + backoff; live 5/5 cold calls |
| 004 | `issues/004-sector-taxonomy-list-sectors.md` | Sector taxonomy and `list_sectors` | done | `uv run pytest` — 84 passed | `3b75ab1` | 36-name fixture, offline `list_sectors`, shared normalizer |
| 005 | `issues/005-sector-performance.md` | `get_sector_performance` | done | `uv run pytest` — 99 passed | `33558b4` | KSE-100-derived aggregates; no official sector index level |
| 006 | `issues/006-company-financials.md` | `get_company_financials` | done | `uv run pytest` — 116 passed | `1927542` | derived TTM EPS, typed nulls for dividend/book value, 24h cache |
| 007 | `issues/007-pdf-financial-parser.md` | PDF financial parser | done | `uv run pytest` — 140 passed | `684bce1` | OGDC Q1-2027 filing fixture; fills dividend 5.00 and BVPS 366.81; opt-in enrichment |
| 008 | `issues/008-reliability-harness-results-json.md` | Reliability harness and results JSON | done | `uv run pytest` — 221 passed; `-m reliability` — 17 passed | `1531d0c` | Shared validators, results history, network guard, unit CI green; feature commit `e618348` |
| 009 | `issues/009-live-scheduled-suite.md` | Live scheduled suite | done | `uv run pytest` — 246 passed; `-m reliability` — 17 passed; `-m live` — 4 passed (full 100-symbol run 2m58s) | `d67694a` | second surface: main-site market summary (`data-srip`); separate `results/live/history.json` and `live.yml`; CI live run 46933600083 green, 4/4 |
| 010 | `issues/010-source-tos-quota-gate.md` | Source ToS and quota gate (HITL) | done | docs review; `uv run pytest` — 221 passed | `1d7eae5` | `docs/source-policy.md`; public live PSX demo risk accepted; Gemini limits recorded |
| 011 | `issues/011-tool-use-eval-harness.md` | Tool-use eval harness | done | `uv run pytest` — 297 passed; real eval — 9/10 (90%), 10 requests, 1m52s | `34826f1` | `evals/prompts.yaml`, in-memory schemas, forced Gemini tool calls, `results/eval/history.json`, separate `eval.yml`; 3.5 default, 12s pacer, 0.9 CI gate; unit 46939963554 green, eval 46939870373 skipped without secret |
| 012 | `issues/012-pypi-packaging-uvx.md` | PyPI packaging and `uvx` | done | `uv run pytest` — 311 passed; wheel/sdist built; verify_dist + clean-venv stdio smoke passed; `uvx --from <wheel> psx-mcp` launched 0.1.0 | `8be03a0` | Publishes as `psx-mcp-harness` (name `psx-mcp` taken); scripts `psx-mcp`/`psx-mcp-harness`/`psx-eval`; eval extra; packaged prompts; tag trusted-publishing workflow; package CI job; unit run 46953225611 green (package job included) |
| 013 | `issues/013-docker-streamable-http-deploy.md` | Docker and Streamable HTTP deploy | done | `uv run pytest` — 332 passed; image built; image verify + container `/health` + HTTP smoke passed; stdio still default | pending | Multi-stage non-root image, HTTP `/mcp` + `/health`/`/ready`, `render.yaml` (schema-valid), `unit.yml` container job; actual Render deploy awaits maintainer access |
| 014 | `issues/014-nextjs-status-dashboard.md` | Next.js status dashboard | todo | | | Unblocked by 008 |
| 015 | `issues/015-psx-agent-chat-proxy.md` | PSX Agent chat and server proxy | blocked | | | Blocked by 013 |
| 016 | `issues/016-playwright-e2e-ci.md` | Playwright E2E and CI | blocked | | | Blocked by 014 |
| 017 | `issues/017-v1-hardening-release.md` | v1.0 hardening and release | blocked | | | Blocked by 009 |

Status values: `todo`, `in_progress`, `done`, `blocked`.

## Current

- Current issue: none
- Next issue: 014 (Next.js status dashboard)
- Started: 2026-11-29

## Decisions & blockers

- 2026-11-29 — Repo `furqaniq/psx-mcp-harness`, public, created via Composio (GitHub account `furqaniq`). Public chosen for free GitHub Actions and portfolio review, per the PRD.
- 2026-11-29 — `uv` 0.13.10 installed to `~/.local/bin` (official installer, no sudo) because issue 001 requires `uv run`/pyproject.
- 2026-11-29 — Each issue is implemented by a dedicated subagent. The orchestrator owns `spine.md`, git state, and the approval gate; the subagent owns one issue's TDD, de-slop, and verification.
- 2026-11-29 — Commit directly to `main` (no feature branches), one issue per commit series.
- 2026-11-29 — Open gate (issue 010): scraping ToS and Gemini free-tier quotas must be confirmed before production reliance and unattended schedules.
- 2026-11-29 — Source change: the PSX Data Portal JSON endpoints now return 404 (market-watch, timeseries, symbols). The working source is the server-rendered company page (`/company/<SYMBOL>`), so issue 001 parses that HTML behind the same narrow `QuoteSource` interface. The PRD's "JSON client" decision is superseded for quotes; sector/financials sources must be re-verified in issues 005–007.
- 2026-11-29 — Issue 001 note: `previous_close` requires PSX's `LDCP` stat; symbols that omit it return `parse_failure` rather than a derived value (no-fabrication policy).
- 2026-11-29 — Politeness fact for issue 003: `https://dps.psx.com.pk/robots.txt` returns 404, so RFC 9309 treats it as allow-all; only a 200 plain-text robots file may deny paths. The site's legal notice still prohibits redistribution/commercial use of market data — decision deferred to issue 010.
- 2026-11-29 — HTTP defaults from live measurement (3.3–28s page loads): 20s per-request timeout, 45s per-call deadline, one transport retry, 3 attempts for 429/5xx, keep-alive client closed by the server lifespan.
- 2026-11-29 — Sector taxonomy: the KSE-100 capture already yields the 36 real PSX sector names, so issue 004 derives its versioned fixture from those company pages instead of scraping further. `/sector-summary` is a JS shell with no server-rendered table and no XHR; `/indices/BKTI` returned no usable payload.
- 2026-11-29 — Issue 005 decision (user-approved): compute sector performance from the real KSE-100 constituent table (SYMBOL, NAME, LDCP, CURRENT, CHANGE, CHANGE (%), IDX WTG (%), IDX POINT, VOLUME) plus the committed sector map. No official per-sector index level is served, so `index_value` is null with a note; sector contribution comes from summed `IDX POINT` and index-weight-weighted change.
- 2026-11-30 — Issue 007 source decision: the structured company page stays the primary financials source; a PDF filing is a supplementary source merged only where it adds a value (dividend, book value, missing quarter/market-cap fields), and the page value wins on conflict. PDFs are indexed by a small committed symbol→filing registry, not guessed per symbol. An unparseable/unavailable filing degrades to the structured result and surfaces a typed `parse_failure`/`source_unavailable` in the response's filing block; it does not fail the whole tool. The parser itself raises the typed error.
- 2026-11-30 — Issue 007 fixture: real PSX filing document 288050, OGDC "Transmission of Quarterly Report for the Period Ended September 30, 2026" (announced 2026-10-30), 64 pages. It publishes Q1-2027 EPS 13.60, Q1-2026 EPS 8.91, dividend Rs 5.00/share, market cap Rs 1,362 billion as of 2026-09-30, equity components summing to Rs 1,577,617,473 thousand, and 4,300,928 thousand average shares. Measured live PDF throughput 11,389 B/s (165s for 1.8 MB); a full live enriched call parsed in 213.61s, which is why enrichment stays opt-in.
- 2026-12-01 — Issue 008 results contract: `results/reliability/history.json`, schema version 1, newest run last, capped at 50, pass rate = passed / (passed + failed) with skipped excluded, atomic writes, malformed history fails loudly. The dashboard reads only this file; latest run is `runs[-1]`. CI appends and commits it on `main` with `[skip ci]`; PRs never commit results.
- 2026-12-01 — Issue 008 offline guarantee: the default pytest suite runs with `-m "not live"` and an autouse fixture blocks `socket.connect`/`connect_ex`/`create_connection` for every non-live test. respx still intercepts at the httpx transport layer. Any new test that needs a real socket must be marked `live`.
- 2026-12-01 — Issue 008 CI: `.github/workflows/unit.yml` runs ruff, format, mypy, the full offline suite, then the reliability suite with results output; results are committed back on pushes to `main` with a bounded pull-rebase-push retry. The job still fails when either pytest run fails.
- 2026-12-01 — Issue 008 CI follow-up: the first run rejected `--reliability-results` because the option was declared in `tests/conftest.py`, which loaded for collection but not for argument parsing on the runner. Pytest hooks now live in a root `conftest.py`, and `PSX_RELIABILITY_RESULTS` is an equivalent output path (CI uses it; the CLI option wins when both are set). CI run `46495886375` is green and recorded a clean `ci: true` run at `cf48bcb`.
- 2026-12-01 — Issue 010 started: the ToS/quota gate is HITL. Evidence (source terms, `robots.txt`, third-party options, Gemini free-tier limits) is being gathered first; no code changes and no source removal happen until the maintainer signs off on the recorded decisions.
- 2026-12-01 — Issue 010 source decision (maintainer sign-off): `dps.psx.com.pk/robots.txt` is 404 (allow-all under RFC 9309); `www.psx.com.pk/robots.txt` allows all except `/cgi-bin/`. PSX's Terms of Use permit only a personal, non-commercial copy and prohibit robots/caching/redistribution; the PSX Market Data Legal Notice prohibits unlicensed dissemination, transmission, sale, and commercial use of prices, volumes, index levels, and PUCARS. The maintainer chose a public portfolio deployment with live PSX data and accepted the risk; mitigations are attribution, the not-affiliated/delayed/not-advice disclaimer, no resale or bulk export, rate limits, and takedown readiness. Full record: `docs/source-policy.md`.
- 2026-12-01 — Issue 010 suite decisions (maintainer sign-off): the live suite runs once per day at low volume (manual dispatch allowed, never on PRs) and commits only pass/fail, timings, and derived drift, never raw payloads. Cross-checking uses a second PSX surface (main-site market summary vs the Data Portal company page), not a third party. No aggregator is admitted: Capital Stake is a commercial/PSX-authorised redistributor, Sarmaaya bans bots and redistribution, and Mettis is subscription-based. The real fixtures stay with provenance and takedown notes.
- 2026-12-01 — Issue 010 Gemini decision (maintainer sign-off): `gemini-3.1-flash-lite` is on the free tier and supports function calling. The docs no longer publish static per-model RPM/RPD; limits are per project and visible only in AI Studio (sign-in required), and RPD resets at midnight Pacific. The eval is therefore fixture-backed (no live PSX data to Google), capped at 10 requests per run and one run per day, with a `PSX_GEMINI_MAX_REQUESTS_PER_RUN` guard added in issue 011.
- 2026-12-02 — Issue 009 live-suite design: the second PSX surface is `https://www.psx.com.pk/market-summary/`, parsed in `sources/market_summary.py` through each row's `data-srip` attribute; one request yields the whole board, and it is used only for the drift check, never as a default quote source. Tolerances: coverage ≥95% of the 100-symbol KSE-100 universe; drift `max(Rs 0.50, 1%)` over 10 liquid symbols; P/E 0–500 and positive market cap for 5 large caps; KSE-100 exactly 100 rows, weights 100% ± 0.5, sector weighted change ±15%, contribution ±5,000 points, and no fabricated sector index level. All are documented in `docs/live-suite.md` and overridable by env vars.
- 2026-12-02 — Issue 009 results and CI: live runs write `results/live/history.json` with `"harness": "live"`, separate from the reliability history, via `--live-results` or `PSX_LIVE_RESULTS`. The `live` marker now requires `tool`, `case`, and `description`, so each case is named in the results JSON. `.github/workflows/live.yml` runs weekdays at 10:30 UTC (after the session) plus manual dispatch, never on PRs, with a 45-minute timeout, and commits only the results JSON on `main` with `[skip ci]`; a live failure stays in that workflow. A full run is about 107 sequential requests and took 2m58s on 2026-12-02 with 100/100 coverage. The first dispatched CI run (`46933600083`) was green in 2m47s and committed `results/live/history.json` at `1e4301b`.
- 2026-12-02 — Issue 011 eval design: `evals/prompts.yaml` holds ten prompts covering all five tools. The runner lists the server's real tool names, descriptions, and JSON schemas through an in-memory `fastmcp.Client(create_server())` and never calls a data tool, so no PSX payload reaches Gemini. Generation is forced with `mode=ANY`, `temperature=0`, `attempts=1`, a 45s per-request timeout, and `v1beta`; Gemini 3.1 gets `thinking_budget=0` while 3.5 rejects that value. The default model moved from 3.1 to `gemini-3.5-flash-lite` because 3.1 returned intermittent `503` high-demand on 2026-12-02; `PSX_GEMINI_MODEL` can pin 3.1. Results go to `results/eval/history.json` (`harness: eval`, schema v1, 50-run cap, atomic writes) with expected/actual calls and per-kind failure counts.
- 2026-12-02 — Issue 011 quota/CI decision: the hard cap stays 10 requests per run and one run per day. A `RequestPacer` spaces calls by `PSX_GEMINI_MIN_INTERVAL_SECONDS` (default 12s) because ten rapid calls hit the free-tier `429` limit. `.github/workflows/eval.yml` runs daily and on manual dispatch, never on PRs, with a 15-minute timeout and a 0.9 minimum pass rate; it commits results on `main` with `[skip ci]`. The first real run measured 9/10 (90%): `quote.mcb` still selects `search_symbol`, and that failure stays in the history rather than being hidden by deleting the prompt. The GitHub secret `GEMINI_API_KEY` still needs to be added before the scheduled live-model path runs; the local key lives only in the ignored `.env`.
- 2026-12-03 — Issue 012 naming decision (maintainer): `psx-mcp` is already taken on PyPI by a different project (`revolutionarybukhari/psx-mcp`, v0.1.1), so the distribution publishes as **`psx-mcp-harness`**. The import package stays `psx_mcp`; console scripts are `psx-mcp`, `psx-mcp-harness`, and `psx-eval`. `uvx psx-mcp-harness` (or `uvx --from psx-mcp-harness psx-mcp`) is the published install path. README must warn that `uvx psx-mcp` installs the unrelated PyPI project. Distribution-name metadata and tags use `psx-mcp-harness`; version stays `0.1.0` until a release bump.
- 2026-12-03 — Issue 012 packaging design: version is read from installed distribution metadata and passed to FastMCP, so MCP `serverInfo` reports it. Eval-only dependencies (`google-genai`, `pyyaml`) moved to the `[eval]` extra; the server wheel keeps only runtime deps. The eval catalogue is also shipped as `psx_mcp/data/prompts.yaml`, with an offline byte-equality test against `evals/prompts.yaml`, so `psx-eval` works from an installed wheel. `scripts/verify_dist.py` checks wheel/sdist contents, entry points, runtime metadata, and the extra; `scripts/smoke_stdio.py` launches an installed console script over MCP stdio and calls the two offline tools. The `unit.yml` package job builds and runs both checks on every push/PR. `publish.yml` builds on `v*` tags or manual dispatch and publishes with PyPI trusted publishing (`environment: pypi`, `id-token: write`) only on a tag push or explicit manual `publish=true`; the tag must equal the package version. Actual PyPI publication is not performed in this issue: it requires the maintainer to create the PyPI project/trusted publisher and push the first `v0.1.0` tag.
- 2026-12-03 — Issue 013 deployment design: `main()` stays stdio by default; `PSX_MCP_TRANSPORT=http` selects stateless Streamable HTTP at `/mcp`, with `PORT` (host-injected) overriding `PSX_MCP_PORT` and `PSX_MCP_HOST` defaulting to `0.0.0.0`. Port validation is skipped in stdio mode so an unrelated `PORT` cannot break `uvx`. `/health` and `/ready` return the same process-state JSON and never call PSX, so a PSX outage cannot cause the host to kill a healthy server. The image is a multi-stage `python:3.12-slim` build with only runtime dependencies, a non-root user, and a `PORT`-aware Python healthcheck; FastMCP's declared `pyyaml` server dependency is kept rather than stripped. `render.yaml` is validated against Render's blueprint schema, uses `autoDeployTrigger: commit`, and leaves `PORT` to Render. The `unit.yml` container job builds the image, verifies absent test/eval modules, starts the container, waits for `/health`, and runs `smoke_http.py` schema-parity and offline-tool checks. Actual Render deployment is not performed: it requires maintainer Render access to apply the Blueprint and run the hosted smoke.

## Session log

| Date | Issue | Result | Commit | Notes |
|---|---|---|---|---|
| 2026-11-29 | — | setup | `52bc90b` | Preflight, repo created and pushed, scaffold committed |
| 2026-11-29 | 001 | done | `2921e50` | uv project, FastMCP `get_quote`, typed errors, HTML client + real fixture, 13 tests green |
| 2026-11-29 | 002 | done | `fee1450` | KSE-100 index fixture, tiered `search_symbol`, 25 new offline tests |
| 2026-11-29 | 003 | done | `aaada6f` | TTL cache, stale-serve, coalescing, polite HTTP with robots + backoff, 72 tests |
| 2026-11-29 | 004 | done | `3b75ab1` | 36-sector taxonomy fixture, offline `list_sectors`, 84 tests |
| 2026-11-29 | 005 | done | `33558b4` | KSE-100-derived sector aggregates, 15 new offline tests, 99 total |
| 2026-11-30 | 006 | done | `1927542` | company financials: derived TTM EPS, typed nulls, 24h cache, 116 tests |
| 2026-11-30 | 007 | done | `684bce1` | PDF filing parser: OGDC Q1-2027 fixture, fills dividend/BVPS, graceful fallback, 24 new tests, 140 total |
| 2026-12-01 | 008 | done | `1531d0c` | reliability harness: 4 validator modules, 17 fixture cases, results history, socket-blocked offline suite, unit CI; feature `e618348`, CI green `cf48bcb` |
| 2026-12-01 | 010 | done | `1d7eae5` | source policy + sign-off: accepted-risk public live PSX demo, daily low-volume live CI, second PSX surface cross-check, fixtures retained, fixture-backed Gemini eval |
| 2026-12-02 | 009 | done | `d67694a` | live suite: 4 cases, main-site second surface, separate live history and workflow; full run 100/100 coverage in 2m58s; CI live run 46933600083 green |
| 2026-12-02 | 011 | done | `34826f1` | eval harness: 10 prompts, in-memory schemas, forced 3.5 tool calls, 9/10 baseline, 10 requests, 12s pacer, separate eval CI; unit run 46939963554 green, eval run 46939870373 skipped without secret |
| 2026-12-03 | 012 | done | `8be03a0` | packaging: distribution `psx-mcp-harness`, metadata version in serverInfo, `[eval]` extra, packaged prompts, verified wheel/sdist + clean-venv stdio smoke, package CI job, tag trusted-publishing workflow; unit run 46953225611 green; actual PyPI publish awaits maintainer tag/publisher setup |
| 2026-12-03 | 013 | done | pending | Docker + Streamable HTTP: stdio default, `/mcp` + `/health`/`/ready`, non-root multi-stage image, Render blueprint, container job; 332 tests, image verify + HTTP schema-parity smoke passed; actual Render deploy awaits maintainer access |
