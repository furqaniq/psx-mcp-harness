# PRD — `psx-mcp`: PSX MCP Server, Test Harness, and Status Dashboard

## Problem Statement

The Pakistan Stock Exchange publishes market data but offers no official public API and no structured interface designed for LLM or agent consumption. Retail investors in Pakistan therefore rely on fragmented, manual tooling — broker terminals, WhatsApp groups, and hand-maintained spreadsheets — to answer basic questions about a stock's price, fundamentals, or sector performance. An LLM asked "what's OGDC trading at?" or "compare fertilizer sector performance" has no reliable, structured way to retrieve accurate PSX data, and no existing open-source MCP server covers PSX.

Because any such server must depend entirely on scraping public sources (there is no licensed data feed at this project's scale), reliability cannot be assumed. Sources change markup without notice, PDFs use inconsistent formats, and JSON endpoints are unofficial and unstable. Without active monitoring, breakage is discovered only when users report wrong or missing answers. Separately, even a correct scraper can be paired with an LLM that selects the wrong tool or passes the wrong arguments — a distinct failure mode that needs its own verification. Finally, recruiters and other reviewers need to evaluate the project without installing an MCP client or running anything locally.

## Solution

Build `psx-mcp`, an open-source MCP server that exposes PSX quotes, company financials, sector performance, and symbol search as a clean, typed tool interface any MCP client (Claude Desktop, Claude Code, opencode, etc.) can consume. Every response discloses its data timestamp and source, returns a clear typed error rather than a fabricated value on failure, and carries a "not investment advice / data may be delayed" disclaimer.

Surround the server with two independent harnesses that catch different failure classes: a reliability/scraper-correctness suite (schema validation, sanity bounds, cross-source consistency, symbol coverage, run both against fixtures and live sources) and an LLM tool-use eval that drives a model against the server's real tool schemas and diffs its tool call against expected ground truth. Add a third harness — Playwright E2E — that verifies the dashboard itself works for a real visitor.

Surface results in a small Next.js dashboard: a status view showing pass/fail history from the harnesses, and a PSX Agent view letting a visitor hold a conversation with the hosted server without installing anything. The agent answers in a chat-style transcript that accumulates turns, and before each answer it surfaces the tool call it made — tool name, arguments, and latency — so the response is explainable rather than opaque. The dashboard reads committed JSON results (no database) and proxies any secret-bearing calls server-side so no key ever reaches the browser.

The entire stack stays free of charge at this project's scale or open source, with no paid infrastructure.

## User Stories

1. As a retail investor, I want to ask an LLM "what's OGDC trading at" and get the current price, change, and percent change, so that I can make an informed decision without opening a broker terminal.
2. As a retail investor, I want the quote to include a data timestamp and freshness note, so that I know whether the number is current or stale.
3. As a retail investor, I want a clear disclaimer on outputs, so that I understand the data may be delayed and is not investment advice.
4. As a retail investor, I want a clear error when a source is down rather than a guessed number, so that I am never misled by fabricated data.
5. As a retail investor, I want to ask about a company by name (e.g. "meezan bank") and have it resolve to the correct ticker, so that I don't need to know ticker symbols.
6. As a retail investor, I want fuzzy company-name to ticker resolution, so that minor typos or partial names still return the right company.
7. As a retail investor, I want to ask for EPS, P/E, dividend yield, market cap, and book value per share, so that I can assess a company's fundamentals in one place.
8. As a retail investor, I want EPS reported both TTM and for the latest quarter, so that I can judge both trailing and recent performance.
9. As a retail investor, I want sector index value, change, and top gainers/losers, so that I can see how a whole sector is performing.
10. As a retail investor, I want to compare two sectors (e.g. fertilizer vs. commercial banking), so that I can weigh sector-level opportunities.
11. As a retail investor, I want a canonical list of PSX sectors, so that I know which sector names are valid to ask about.
12. As a retail investor, I want each financial figure to cite its source, so that I can trust and independently verify the number.
13. As a developer, I want a typed MCP interface with well-documented tool schemas, so that I can build a portfolio tracker or alert bot on top of it.
14. As a developer, I want to install the server via `uvx` locally, so that I can run it without cloning or building the project.
15. As a developer, I want to connect to a hosted Streamable HTTP endpoint, so that I can use the server without hosting it myself.
16. As a developer, I want the server distributed on PyPI, so that installation and versioning are standard and reliable.
17. As a developer, I want responses to follow a stable, documented schema, so that my integration doesn't break on internal changes.
18. As a developer, I want short-TTL caching of quotes and longer-TTL caching of financials/sector data, so that I get fast responses and the scraped sources aren't hammered.
19. As a developer, I want the server to respect robots.txt and back off on failures, so that my usage doesn't get the source blocked or the service rate-limited.
20. As a developer, I want an invalid symbol to return a typed error, so that my code can distinguish "no such symbol" from "source unavailable."
21. As a developer, I want the server containerized as a single image, so that deployment is reproducible and portable.
22. As a developer, I want the production image free of test-only dependencies, so that it stays small and has a reduced attack surface.
23. As an analyst or student, I want sector-level aggregate statistics and comparisons, so that I can do research without assembling data by hand.
24. As an analyst or student, I want fundamentals (P/E, dividend yield, book value) for large-cap companies, so that I can compare valuations across firms.
25. As an analyst or student, I want sector index sanity checks, so that I can trust the numbers aren't scraper garbage.
26. As a maintainer, I want schema validation of every tool's output, so that silent nulls and wrong field types are caught automatically.
27. As a maintainer, I want sanity checks (price > 0, high ≥ low, % change consistent with price delta, P/E within plausible bounds), so that obviously wrong data fails loudly in CI.
28. As a maintainer, I want cross-source consistency checks where multiple sources exist, so that drift between sources is flagged before users see it.
29. As a maintainer, I want symbol-coverage reporting across a fixed list (e.g. KSE-100 constituents) expressed as a pass percentage, so that I can track coverage over time.
30. As a maintainer, I want a fast fixture-backed unit suite that runs on every push, so that regressions are caught in seconds without hitting live sources.
31. As a maintainer, I want a live suite marked separately and run on a schedule, so that real-source breakage is detected without making every push depend on external sites.
32. As a maintainer, I want the live suite to alert me when a source's markup changes, so that I learn about breakage from CI rather than from user bug reports.
33. As a maintainer, I want recorded HTML/JSON fixtures committed in-repo, so that unit tests are deterministic and need no external service.
34. As a maintainer, I want the reliability harness to run in GitHub Actions for free on a public repo, so that CI costs nothing.
35. As a maintainer, I want the dashboard UI bug and a scraper bug to fail independently in CI, so that I can tell which part of the system broke.
36. As a maintainer, I want a fixed set of natural-language eval prompts with expected tool and arguments as ground truth, so that tool-use correctness is measured objectively.
37. As a maintainer, I want the eval to drive a real LLM against the server's actual tool schemas via an in-memory MCP client (no real transport), so that the test is fast and measures tool selection rather than network behavior.
38. As a maintainer, I want the eval to force tool-calling mode, so that the test measures tool selection rather than the model's general trivia knowledge.
39. As a maintainer, I want the eval to flag wrong tool, missing args, or mismatched arg values, so that I get specific, actionable failures.
40. As a maintainer, I want eval results written to a JSON file consumed by the dashboard, so that tool-use quality is visible over time.
41. As a maintainer, I want the eval to use a free-tier LLM (Gemini 3.1 Flash-Lite), so that running it unattended costs nothing.
42. As a maintainer, I want documented free-tier request limits, so that I can schedule the eval without exceeding quotas.
43. As a portfolio reviewer, I want a hosted status page I can open in a browser, so that I can assess the project's reliability at a glance without installing anything.
44. As a portfolio reviewer, I want the status view to show pass/fail history from both harnesses (last N runs, success % trend), so that I can judge whether the project is actively healthy.
45. As a portfolio reviewer, I want a live-demo form where I can type a question and see real tool output, so that I can evaluate the product experience directly.
46. As a portfolio reviewer, I want the dashboard to degrade gracefully when results are missing or the server is unreachable, so that a fresh deploy or outage doesn't show a broken page.
47. As a portfolio reviewer, I want no secrets visible in browser requests, so that I can trust the demo is implemented securely.
48. As a visitor, I want the live demo to show a clear error when the hosted server is down, so that I'm not left staring at an infinite spinner.
49. As a security-conscious reviewer, I want all secret-bearing calls (Gemini key, MCP auth token) proxied server-side via route handlers, so that no secret is ever shipped to the browser.
50. As a maintainer, I want Playwright E2E tests covering the status view and live-demo flow, so that dashboard regressions are caught automatically rather than by manual spot-checking.
51. As a maintainer, I want Playwright to run headless against a deployed or locally-served build in its own CI job, so that dashboard failures fail independently of Python harness jobs.
52. As a maintainer, I want a network-tab assertion that no key or token appears in any browser-visible request/response, so that secret leakage is caught by test, not by audit.
53. As a maintainer, I want a versioned milestone path (v0.1 → v1.0), so that scope is delivered incrementally and each stage is demoable.
54. As a maintainer, I want full KSE-100 coverage by v1.0 with hardened caching, so that the tool is genuinely useful across the market.
55. As a contributor, I want a clear README with both local (`uvx`) and hosted-connector install paths, so that I can adopt and contribute quickly.
56. As a contributor, I want the scrapers to be modular enough to fix or extend per-source, so that I can submit a PR to fix a broken source without touching unrelated code.
57. As an operator, I want the server to survive brief source outages via caching, so that transient upstream failures don't immediately break user queries.
58. As an operator, I want the server to avoid aggressive polling of scraped sources, so that the service stays within acceptable use and isn't blocked.
59. As an operator, I want the MCP server deployable to a free-tier host over Streamable HTTP, so that hosting incurs no cost.
60. As an operator, I want to know that free-tier hosts may cold-start or sleep, so that I can set expectations about demo latency.
61. As a visitor, I want the PSX Agent to answer in a chat-style transcript within one window, so that asking a question feels like a conversation rather than a one-shot form.
62. As a visitor, I want to see the tool the agent called, with its arguments, before each answer, so that I can understand how the response was produced.
63. As a visitor, I want the tool call shown as a distinct step before the response, so that I can tell the model's action apart from the data it returned.
64. As a visitor, I want earlier turns to stay visible as I ask more questions, so that I can follow the thread of the conversation.
65. As a visitor, I want a pending indicator while the agent resolves the tool, so that I know my question is being handled.
66. As a visitor, I want a clear button that resets the conversation, so that I can start over without reloading the page.
67. As a visitor, I want a failed tool call to appear as a message in the conversation with a clear reason, so that I know what went wrong and what to try next.
68. As a maintainer, I want the chat transcript and the surfaced tool call covered by Playwright, so that the conversational behavior and tool transparency don't silently regress.

## Implementation Decisions

### Modules to build or modify

- **MCP tool layer** — one handler per tool (`get_quote`, `get_company_financials`, `get_sector_performance`, `search_symbol`, `list_sectors`), each responsible for orchestration, response assembly, freshness/source metadata, and the disclaimer flag. Stretch tools (`get_historical_prices`, `get_index_summary`, `get_announcements`) are designed-for but deferred past v1.
- **Data access layer** — split into distinct source clients so each can be fixed and tested in isolation:
  - A PSX Data Portal JSON client (quotes, sector data) treated as unofficial/unstable.
  - An HTML scraper for the PSX main site (listed companies, announcements).
  - A PDF parser for financial statements (the highest-effort, most fragile component).
  - Optional fallback/cross-check clients for third-party aggregators.
  Each source client exposes a narrow, source-agnostic interface returning typed domain objects, so the tool layer does not know which source answered.
- **Domain models / validation layer** — Pydantic models defining the canonical shape of every response (quote, financials, sector performance, symbol, error). All source-client output is validated into these models before reaching the tool layer, so schema drift is caught at the boundary.
- **Cache layer** — in-memory TTL cache wrapping source calls, with a short TTL for quotes (1–5 min) and a longer TTL for financials/sector data (24h). Also serves as the outage buffer.
- **Symbol resolution module** — holds the canonical ticker list and sector taxonomy, performs exact-ticker and fuzzy company-name matching, and is the single source of truth for valid symbols/sectors.
- **Error model** — a typed error taxonomy distinguishing unknown symbol, source unavailable, parse failure, and rate-limited/backoff, returned to clients instead of fabricated values.
- **Reliability harness** — pytest suites: fixture-backed unit tests (every push) and live-marked tests (scheduled), sharing a common set of validators (schema, sanity bounds, consistency, coverage).
- **Tool-use eval harness** — prompt/ground-truth dataset, an in-memory MCP client driver, a Gemini client wrapper, and a diff/scoring component that writes structured JSON results.
- **Playwright E2E harness** — dashboard specs for status rendering, empty-state handling, agent conversation happy path, tool-call surfacing, transcript accumulation, clear/reset, error surfacing, and secret-exposure assertion.
- **PSX Agent chat module** — the client-side conversation controller behind the agent view: appends user and assistant turns, renders a per-turn tool-call trace (tool name, arguments, latency, cache state), shows a pending state while the tool resolves, auto-scrolls the transcript, and resets on clear. The server side is a route handler that runs the model/tool loop and returns the tool call plus validated payload per turn; the browser never holds a key.
- **Next.js dashboard** — status view (reads committed results JSON), PSX Agent conversation view (chat transcript with surfaced tool calls), and route handlers that proxy secret-bearing calls to the hosted MCP server.
- **CI workflows** — separate jobs for unit tests, scheduled live checks, eval, and Playwright, so different failure classes fail independently.
- **Packaging/deployment** — PyPI packaging (`uvx` install), a single production Docker image, and free-tier deployment of the server (Streamable HTTP) and dashboard.

### Interface and contract decisions

- **Transport:** the server supports stdio (local/`uvx`) and Streamable HTTP (hosted). Tool schemas are identical across transports.
- **Response envelope:** every successful tool response includes the data payload plus data timestamp, source reference, and the "not investment advice / data may be delayed" disclaimer. Every failure response is a typed error with a machine-readable kind, never a value with defaulted fields.
- **Tool signatures:** `get_quote(symbol)`, `get_company_financials(symbol)`, `get_sector_performance(sector)`, `search_symbol(query)`, `list_sectors()`. Field-level shapes are defined by the domain models (quote: price, change, % change, OHLC, volume, timestamp; financials: EPS TTM + latest quarter, P/E, dividend yield/last dividend, market cap, book value/share, sector, source; sector: index value/change, top gainers/losers, aggregate stats).
- **Freshness contract:** timestamps reflect the source's data time, not the request time; freshness note describes staleness.
- **Validation contract:** no tool returns unvalidated data; all responses pass the domain models.
- **Search contract:** exact ticker match ranks above fuzzy name match; unknown input returns an empty/typed result rather than an error-as-guess.
- **Eval contract:** each prompt has an expected tool and expected arguments; scoring flags wrong tool, missing args, and mismatched arg values separately. Results are emitted as JSON with per-prompt detail plus aggregate pass rate.
- **Dashboard data contract:** the dashboard reads committed results JSON (no database); schema is stable enough for both the status view and Playwright assertions. Missing file is a supported empty state.
- **Agent conversation contract:** the PSX Agent view is a single-window, multi-turn transcript. Each assistant turn surfaces its tool call (tool name, arguments, latency, cache state) before the validated response, so the answer is attributable. Turns accumulate in order and are never replaced; a pending state appears while the tool resolves; clearing resets to the empty state. Failed calls render as an assistant turn with a typed reason, not a silent failure. Transcript state is per-session and in-memory only.
- **Secret-handling contract:** browser never sees the Gemini key or MCP auth token; all such calls go through server-side route handlers.
- **Hosting:** MCP server on Render or Railway free tier; dashboard on Vercel or Cloudflare Pages free tier; GitHub public repo for source and CI.

### Architectural decisions

- **Harness is first-class**, not an afterthought, because the server is scrape-dependent.
- **Two independent harnesses** (reliability vs. tool-use) cover different failure modes; a third (Playwright) covers the UI layer. Dashboard UI bugs and scraper bugs must fail independently.
- **No database at this scale** — committed JSON/CSV written by CI; Turso (libSQL) is an optional later upgrade path if queryable history is needed.
- **Only the MCP server is containerized.** Harness code runs directly on GitHub Actions runners; a second Dockerfile would add build overhead without adding isolation. The production image excludes test-only dependencies.
- **Free/open-source only** — managed Postgres/Supabase/MongoDB, paid Cloudflare tiers, and licensed real-time feeds are explicitly excluded.
- **Scraping legality is an open gate** — confirm each source's ToS before production reliance; PSX Data Portal JSON treated as unofficial/unstable until proven otherwise.

### Schema decisions

- Domain models define all tool outputs and errors; source-specific raw shapes never leak past the data access layer.
- Sector taxonomy is canonical and versioned as a fixture so `list_sectors` and sector tests share one source of truth.
- Results JSON schema covers per-run metadata (timestamp, mode, environment) plus per-case pass/fail detail and aggregate metrics, consumed by both the dashboard and Playwright.

### Milestone scoping

v0.1 quote + search for KSE-100 with fixture unit suite; v0.2 sectors + scheduled live checks; v0.3 financials for large caps + tool-use eval; v0.4 Dockerized + Streamable HTTP deploy + PyPI; v0.5 dashboard status + PSX Agent conversation (chat transcript with surfaced tool calls); v0.6 Playwright E2E in its own job; v1.0 full KSE-100 coverage, hardened caching, documented install paths.

## Testing Decisions

### What makes a good test

- Test **external behavior, not implementation details**: assert on the tool's returned payload, error kind, and metadata — not on internal helper calls, private methods, or which source client was invoked.
- Tests must be **deterministic**; fixture-backed unit tests never touch the network, and live tests are explicitly marked and scheduled separately.
- Assertions should encode **domain invariants** (schema shape, sanity bounds, consistency, coverage) rather than snapshot exact numbers that change daily.
- Error paths are first-class: a test for an unknown symbol must assert a typed error, never a fabricated/default value.
- Eval tests assert **tool selection and arguments** against ground truth, separating wrong-tool, missing-arg, and mismatched-value failures.
- E2E tests assert **user-observable behavior** (page renders, form returns output, errors are visible, no secret in network traffic) against a real build.
- Agent E2E tests assert the **conversation contract**: a submitted question produces a user turn, then a tool-call trace, then a response, in that order, and a second question appends a new turn rather than replacing the first.

### Modules to be tested

- **MCP tool layer** — schema, sanity, and consistency for each tool (unit, fixture-backed); live coverage and cross-source drift (live suite).
- **Data access layer** — each source client parsed against recorded fixtures; parse-failure paths return typed errors.
- **Symbol resolution** — exact ticker, fuzzy name, and unknown-input behavior.
- **Cache layer** — TTL expiry, stale-serve on outage, and refresh behavior.
- **Error model** — each error kind is produced under the right condition and serializes correctly.
- **Tool-use eval harness** — scoring logic (wrong tool / missing arg / mismatched value) tested independently of the live LLM.
- **Dashboard** — status rendering, empty-state handling, agent conversation happy path, tool-call surfacing, transcript accumulation, clear/reset, error surfacing, and secret-exposure assertion (Playwright).
- **PSX Agent chat controller** — turn ordering, pending-to-resolved transition, tool-call trace content, auto-scroll, and reset behavior.
- **Dashboard route handlers** — server-side proxying and secret handling (covered via E2E network assertion).

### Prior art / patterns

- **Fixture-backed HTTP mocking** with `respx` for source clients — record real responses into committed HTML/JSON snapshots, then replay in unit tests.
- **In-process tool testing** via FastMCP's built-in client, so tools are exercised through their real schemas without a network transport.
- **Marked live tests** (`@pytest.mark.live`) excluded from the default run and executed on a schedule, so push CI stays fast and offline-safe.
- **In-memory MCP client + forced tool-calling** for eval, mirroring how an MCP client actually invokes tools while keeping the run hermetic and cheap.
- **Playwright specs against a served build**, following standard page-object/role-based selectors and a network-request assertion for the no-secret check.

### Minimum starting case catalog

- Reliability (fixture): quote schema; quote sanity bounds; % change consistency; financials schema; P/E plausibility; sector schema; exact-ticker search; fuzzy-name search; `list_sectors` taxonomy match; unknown symbol returns typed error.
- Live (scheduled): KSE-100 quote coverage with pass %; cross-source price drift beyond tolerance; financials spot-check for large caps; sector index plausible day-over-day range.
- Eval: the ten catalogued prompts mapped to expected tools (`get_quote`, `search_symbol`, `get_company_financials`, `get_sector_performance`, `list_sectors`).
- Playwright: status page renders latest results; missing results handled gracefully; PSX Agent accepts a query and shows the tool call before the response; a second query appends a turn instead of replacing the first; clear resets to the empty state; server errors surfaced as a conversation turn; no secrets exposed to the client.

## Out of Scope

- Brokerage integration, order placement, or trade execution.
- Investment advice or buy/sell recommendations.
- Tick-level real-time data; any licensed real-time feed.
- Historical intraday data in v1 (daily OHLCV only, and even that is post-v1).
- Any paid infrastructure or paid-tier-dependent feature.
- A database or queryable historical store at current scale (Turso is a deferred option only).
- Containerizing the harnesses.
- Stretch tools (`get_historical_prices`, `get_index_summary`, `get_announcements`) beyond design consideration.
- Guaranteeing uptime/latency on free-tier hosts (cold starts accepted for the demo).
- Automated resolution of ToS/legal scraping permissions (must be confirmed manually before production).
- Persistent chat history or cross-session memory for the PSX Agent; the transcript is per-session and in-memory.
- User accounts, authentication, or a login page; the status view and agent stay public.

## Further Notes

- **Open gate — ToS/legal:** confirm scraping is permitted under each source's ToS before production reliance. Treat PSX Data Portal JSON as unofficial/unstable until proven otherwise.
- **Open question — Gemini free-tier limits:** verify current daily/per-minute caps at ai.google.dev before scheduling unattended eval runs; these change frequently.
- **Highest-risk component:** PDF financial-statement parsing — inconsistent formats make it the most fragile and highest-effort part of the build; plan for it to be the least complete at each milestone.
- **Scraping fragility is mitigated, not eliminated** by the scheduled live suite.
- **Free-tier hosting caveat:** Render/Railway free tiers may sleep/cold-start, which is acceptable for the demo but worth noting where latency matters.
- **Tool-call transparency:** the tool call surfaced in the PSX Agent is a human-readable summary (tool name, arguments, latency, cache state), not the raw MCP wire log. It is there to explain how an answer was produced, not to expose transport internals.
- **Conversation state:** the agent transcript is held in memory for the current page session only; reloading starts fresh. This is deliberate — it keeps the dashboard database-free and the demo stateless.
- **Success metrics to track:** MCP client installs / connector adds; % of PSX symbols with working quote + financials coverage; reliability pass rate over time; tool-use eval pass rate; community PR contributions (scraper fixes, new sources).
- **Cost posture:** the entire stack is free or open source at this scale, with no project cost beyond an optional domain name.
