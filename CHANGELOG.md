# Changelog

All notable changes to `psx-mcp-harness` are recorded here. The project follows
a milestone-based delivery path; see [`docs/roadmap.md`](docs/roadmap.md).

## 1.0.0 — 2026-12-03

v1.0.0 delivers five MCP tools, hardened caching and polite HTTP, four
independent harnesses, packaging/HTTP/Docker surfaces, and the Next.js status
dashboard with the PSX Agent. Local artifacts and offline checks pass; the
external publication/deployment gates are listed at the end.

### Added

- **Five MCP tools** over stdio and Streamable HTTP: `get_quote`,
  `search_symbol`, `list_sectors`, `get_sector_performance`, and
  `get_company_financials`.
- **Typed response contracts** for every tool: `ok`, exactly one data/error
  field, and `meta` with source, `fetched_at`, source `data_timestamp`, stale
  flag/note, cache status/age/TTL, and the not-investment-advice disclaimer.
- **Typed error taxonomy**: `unknown_symbol`, `unknown_sector`, `empty_sector`,
  `source_unavailable`, `rate_limited`, `robots_denied`, and `parse_failure`,
  with no fabricated fallback values.
- **Freshness disclosure** from the source's data time, including a 15-minute
  quote staleness rule, explicit null timestamps where PSX publishes none, and
  a forced stale marker when an expired cache entry answers an outage.
- **Hardened cache behavior**: one shared in-memory TTL cache, 120 s quote /
  24 h fundamentals TTLs, per-key in-flight coalescing, stale-serve only for
  source-outage errors, and no caching of errors or filing registry misses.
- **Polite HTTP access**: one keep-alive client, a `robots.txt` gate, full-jitter
  exponential backoff, bounded retries/time budgets, and an identifying user
  agent.
- **Opt-in PDF filing enrichment** for company financials with page-primary
  merge rules, typed nulls, cross-check notes, and graceful fallback when a
  filing is corrupt or unavailable.
- **Fixture reliability harness** (17 cases) with schema, sanity, consistency,
  and coverage validators; a committed results history consumed by the
  dashboard.
- **Scheduled live suite** (4 cases): KSE-100 coverage, cross-source drift,
  large-cap financials, and sector sanity, in a separate results file and CI
  workflow.
- **Gemini tool-use eval** with 10 ground-truth prompts, real server schemas
  through an in-memory MCP client, forced tool calls, separate failure kinds,
  a hard 10-request budget, and a committed results history.
- **Packaging**: `psx-mcp-harness` wheel/sdist, `psx-mcp`/`psx-mcp-harness`/
  `psx-eval` console scripts, an `eval` extra, distribution verification, and a
  clean-venv stdio smoke test.
- **Deployment surfaces**: a multi-stage non-root Docker image, Streamable HTTP
  at `/mcp`, `/health` and `/ready`, and a Render Blueprint.
- **Next.js dashboard**: a build-time status view over the committed results
  and a multi-turn PSX Agent with tool-call traces, validated-data summaries,
  typed failures, and a server-side Gemini/MCP proxy that keeps credentials out
  of the browser.
- **Playwright E2E**: 8 specs over two production builds covering status,
  missing-results, the agent conversation contract, and a no-secrets network
  assertion, in an independent CI job.
- **Release documentation**: architecture, roadmap, release checklist, source
  policy, packaging, deployment, live-suite, eval, agent, and E2E docs, plus
  `scripts/release_check.py` for the offline checks.

### Changed

- Version bumped to **1.0.0** in `pyproject.toml`, `uv.lock`, the dashboard
  package metadata/lockfile, and the dashboard's MCP client identity.
- README finalized around v1.0: the five tools, every install path (`uvx`, local
  wheel, hosted Streamable HTTP, Docker, dashboard), all harness commands,
  known limitations, and milestone/release pointers.
- Version examples in the packaging, eval, and deployment docs now use 1.0.0.
  Historical result fixtures/examples that intentionally record an older run
  were left unchanged.

### Verified

- **336** offline tests passed (4 live tests deselected), plus the **17-case**
  fixture reliability suite.
- The v1.0 live release run covered **100/100 KSE-100 symbols** (100.0%) in
  2 m 58 s; cross-source drift was 10/10 and all four live cases passed.
- The v1.0 eval passed its **0.9** gate at **9/10 (90%)**; the `quote.mcb`
  tool-selection failure remains visible in the committed history.
- **73** dashboard Vitest tests and **8** Playwright E2E specs passed; the
  production dashboard build and `/` + `/agent` smoke passed.
- The **1.0.0** wheel/sdist verified, a clean-venv stdio smoke reported
  `serverInfo.version 1.0.0`, and the Docker image passed verification plus a
  local Streamable HTTP schema-parity smoke.

### Release gates (external, not cleared by this repository)

- **PyPI:** the `psx-mcp-harness` JSON API currently returns 404 and no trusted
  publisher/environment exists. The artifacts verify locally, but
  `uvx psx-mcp-harness==1.0.0` is not published yet.
- **Hosted deploy:** no Render or Vercel credentials are available, so no
  hosted endpoint is claimed. The Blueprint, image, and HTTP path are verified
  locally/CI.
- **Live and eval release runs:** require network access and
  `GEMINI_API_KEY`; the orchestrator/release owner runs them.
- **Tag/GitHub release:** created only after the checklist is green and the
  maintainer approves, so a `v1.0.0` tag cannot trigger a knowingly failing
  PyPI publish.
