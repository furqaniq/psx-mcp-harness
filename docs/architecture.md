# Architecture

`psx-mcp-harness` is a Python MCP server, a set of independent test harnesses,
and a Next.js dashboard. The server is the only component that talks to PSX;
the dashboard talks to the server (and to Gemini) only through a server-side
route handler.

## Data flow

### MCP server

```text
MCP client (Claude Desktop/Code, opencode, …)
  │  stdio                                      or  Streamable HTTP POST /mcp
  ▼
FastMCP registry (src/psx_mcp/server.py)
  │  five typed tools
  ▼
Tool layer (src/psx_mcp/tools/)
  │  orchestration: normalize input, cache, envelope, freshness, disclaimer
  ▼
AsyncTTLCache (src/psx_mcp/cache.py)
  │  fresh hit → return
  │  miss/expired → coalesced load per key
  ▼
Source clients (src/psx_mcp/sources/)
  │  parse HTML/JSON/PDF into Pydantic domain models
  ▼
PoliteHttpClient (src/psx_mcp/sources/http.py)
  │  robots.txt gate, retries, exponential backoff, time budget
  ▼
PSX Data Portal / PSX main site / filing PDFs
```

`search_symbol` and `list_sectors` are offline: they read committed JSON in
`src/psx_mcp/data/` through `importlib.resources`, so they never reach the
network.

### Dashboard and PSX Agent

```text
browser
  ├─ GET /            → server-rendered status page (build-time results JSON)
  └─ POST /api/agent  → Next.js route handler (Node runtime, stateless)
                          ├─ Gemini tool selection + answer
                          └─ MCP client → hosted server /mcp
```

The status page reads `results/reliability/history.json` and
`results/eval/history.json` at build time. There is no database. The agent
route reads `GEMINI_API_KEY` and `PSX_MCP_URL` (and optionally
`PSX_MCP_AUTH_TOKEN`) only in server modules, keeps the transcript in browser
React state, and returns each tool call plus a validated-data summary with the
answer. See [`agent.md`](agent.md).

## Module boundaries

| Boundary | Location | Responsibility |
|---|---|---|
| Server/transport | `src/psx_mcp/server.py` | Build the FastMCP registry, register the five tools, resolve stdio/HTTP transport, expose `/health` and `/ready`, close shared HTTP clients on shutdown |
| Tool layer | `src/psx_mcp/tools/` | Normalize input, call the cache/source, assemble the response envelope and metadata, map source errors to typed tool errors |
| Cache | `src/psx_mcp/cache.py` | In-memory TTL store, per-key in-flight coalescing, stale-serve on accepted outages, cache status/age metadata |
| Domain models | `src/psx_mcp/models.py` | Pydantic response, quote, financials, sector, search, taxonomy, and metadata contracts |
| Error taxonomy | `src/psx_mcp/errors.py` | `ErrorKind` enum, `ToolError`, and the source exception shared by clients and tools |
| Source clients | `src/psx_mcp/sources/` | One client per surface: Data Portal quotes (`psx_portal.py`), company financials (`company_financials.py`), KSE-100 table (`kse100.py`), main-site market summary for the live drift check (`market_summary.py`), and PDF filings (`pdf_filing.py`) |
| Politeness | `src/psx_mcp/sources/http.py` | `robots.txt` decision, user agent, one keep-alive `httpx.AsyncClient`, retry/backoff/time-budget policy |
| Symbol/sector truth | `src/psx_mcp/symbols.py`, `sectors.py`, `data/` | Canonical KSE-100 snapshot, sector taxonomy, filing registry, and packaged eval prompts |
| Reliability harness | `src/psx_mcp/harness/`, `tests/` | Shared validators, fixture loaders, live scoring helpers, results history writer, pytest plugin |
| Eval harness | `src/psx_mcp/evals/`, `evals/prompts.yaml` | Prompt catalogue, in-memory MCP schema bridge, forced Gemini tool calls, scoring, results writer |
| Dashboard | `dashboard/` | Status view, PSX Agent view, `/api/agent` proxy, results loader, no-secrets scan, Playwright E2E |
| CI | `.github/workflows/` | Independent unit/package/container, live, eval, and dashboard/E2E jobs |

Raw source markup never crosses the source-client boundary. Tools see only
validated domain objects, and MCP clients see only the response envelope.

## Response and error contracts

Every tool returns one JSON envelope with `ok`, exactly one of the data field
and `error` populated, and `meta`. `meta` carries:

- `source` — human name plus URL;
- `fetched_at` — when this server made the request (UTC);
- `data_timestamp` — the source's data time, not the request time, when the
  source publishes one;
- `data_age_seconds`, `is_stale`, `freshness_note` — freshness disclosure;
- `cache` — `status` (`hit`, `miss`, `stale`), entry age, and TTL when caching
  applies;
- `disclaimer` — machine-readable not-investment-advice/delayed-data flags.

Failures never contain a defaulted or fabricated value. The error kinds are:

| `error.kind` | Meaning |
|---|---|
| `unknown_symbol` | Blank input, 404, a page without a quote block, or a page for another ticker |
| `unknown_sector` | The sector name is not in the committed taxonomy |
| `empty_sector` | A valid sector has no mapped KSE-100 constituents |
| `source_unavailable` | Network failure, timeout, or exhausted 5xx retry budget |
| `rate_limited` | The source returned 429 for every attempt |
| `robots_denied` | `robots.txt` disallows the path or cannot be retrieved |
| `parse_failure` | The page/PDF loaded but required fields are missing or inconsistent |

## Freshness contract

Freshness always describes the source's data time, not when the request ran.

| Tool | Staleness rule |
|---|---|
| `get_quote` | Stale after 15 minutes of data age; the note names the likely cause (market closed, delay, or clock skew) |
| `get_sector_performance` | Uses the KSE-100 page timestamp; if the page publishes none, `data_timestamp`/`data_age_seconds` are `null` and the note says freshness could not be verified |
| `get_company_financials` | The page's as-of timestamp refers to its market block, not the fiscal period; `is_stale` is only forced for a stale cache serve |
| `search_symbol`, `list_sectors` | The committed snapshot/taxonomy is stale after 180 days |

A stale cache serve always sets `is_stale: true` and appends a source-outage
note, regardless of the underlying data age.

## Cache contract

- One `AsyncTTLCache` per server process, shared by quotes, sector tables, and
  financials.
- Quote and sector keys use the quote TTL (default 120 s). Financials and
  parsed filings use the fundamentals TTL (default 24 h).
- Identical concurrent requests for the same normalized key join one in-flight
  load (`asyncio.Task` + `asyncio.shield`). Different keys load independently.
- Errors are never cached. A prior successful value may answer an outage when
  the error is `source_unavailable`, `rate_limited`, or `robots_denied`; the
  result is marked `stale` with its true age.
- `unknown_symbol`, `unknown_sector`, `empty_sector`, and `parse_failure` do
  not serve stale data.
- A filing registry miss raises an internal signal so `not_indexed` is not
  cached; a bad filing is reported in `financials.filing` and never fails the
  tool.
- The cache is in-memory and per-process. A restart starts cold; free-tier cold
  starts therefore begin with a miss.

See [`../tests/test_hardening.py`](../tests/test_hardening.py) for the
concurrent and repeated-request contract in executable form.

## Politeness contract

One `PoliteHttpClient` per source client owns one lazily created
`httpx.AsyncClient` with keep-alive. Before the first page fetch it resolves
`robots.txt` once per client instance:

- HTTP 4xx means allow-all under RFC 9309;
- a `text/plain` 2xx response is parsed; a disallowed path returns
  `robots_denied` without fetching the page;
- a 2xx response with another content type is not parsed as rules;
- a persistent 5xx/network failure for `robots.txt` refuses to scrape.

Retries apply to 429, 5xx, connect/read timeouts, and connect errors. The delay
before retry `n` (1-based) is
`min(base * 2**(n - 1), cap) * jitter()`, with full jitter in `[0, 1]`.
Defaults: 3 attempts, 1 transport retry, 0.5 s base, 8 s cap, 20 s per request,
and a 45 s total budget covering robots plus retries. Every request sends the
identifying `psx-mcp/1.0` user agent.

## Harnesses and results

| Harness | Entry point | Scope | Results |
|---|---|---|---|
| Fixture reliability | `uv run pytest -m reliability` | 17 cases across all five tools, schema/sanity/consistency/coverage | `results/reliability/history.json` (`harness: reliability`, schema v1, 50-run cap) |
| Offline unit/integration | `uv run pytest` | Every module and tool via FastMCP's in-process client; real sockets blocked | Not written by default |
| Live reliability | `uv run pytest -m live` | 100-symbol coverage, cross-source drift, large-cap financials, KSE-100 sector sanity | `results/live/history.json` (`harness: live`) |
| Tool-use eval | `uv run psx-eval` | 10 prompts, expected tool/arguments, forced Gemini tool calls | `results/eval/history.json` (`harness: eval`) |
| Dashboard E2E | `npm --prefix dashboard run test:e2e` | Status/empty states, agent conversation contract, no secrets in browser traffic | Playwright report (not committed) |

The three committed histories share a versioned envelope; the dashboard and
Playwright consume that shape. Live, fixture, and eval results stay in separate
files so one failure class cannot mask another.

## Deployment surfaces

| Surface | How it runs |
|---|---|
| Local stdio | `uvx psx-mcp-harness`, `uv run psx-mcp`, or an installed wheel |
| Streamable HTTP | `PSX_MCP_TRANSPORT=http` on `psx-mcp`/`psx-mcp-harness`, MCP at `/mcp`, health at `/health` and `/ready` |
| Docker | Multi-stage `python:3.12-slim`, runtime dependencies only, non-root user, `PSX_MCP_TRANSPORT=http` |
| Render | Committed `render.yaml` Blueprint (free Docker web service); applying it requires maintainer access |
| Dashboard | Next.js app deployable to Vercel/free tier with `dashboard` as root; no secrets in the browser bundle |
| CI | `unit.yml` (unit, reliability, package, container, dashboard), `live.yml`, `eval.yml`, `e2e.yml`, `publish.yml` |

`/health` and `/ready` answer from process state only and never call PSX, so an
upstream outage cannot make the platform kill a healthy server. The same tool
registry powers stdio and HTTP, and `smoke_http.py` asserts schema parity
between them.

## Failure isolation

- A source outage becomes a typed error or a stale cache serve; it never becomes
  a fabricated value.
- A bad or slow filing is contained in `financials.filing`; structured
  financials still succeed.
- The live, eval, and E2E harnesses run in separate CI jobs, so scraper
  breakage, model-selection regression, and dashboard regression fail
  independently.
- The dashboard treats missing/invalid results as a supported empty state with
  the regeneration command; it does not invent a run.
- The agent route types every failure (`invalid_request`, `rate_limited`,
  `timeout`, `not_configured`, `mcp_error`, `model_error`, `invalid_payload`,
  or the tool's own kind) and redacts the Gemini key and MCP token.
- The public server and agent have no authentication or per-user rate limiting
  yet. That is a documented release limitation, not an isolation mechanism.
