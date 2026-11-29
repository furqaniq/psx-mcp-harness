# Development Spine

Project: psx-mcp
Repo: https://github.com/furqaniq/psx-mcp-harness
Owner: furqaniq
Visibility: public
Default branch: main
Last updated: 2026-11-29
Mode: normal

## Commands

| Purpose | Command |
|---|---|
| Unit/integration tests | `uv run pytest` (fixture-backed, no network) |
| Lint/format | `uv run ruff check .` and `uv run ruff format --check .` |
| Typecheck/build | `uv run mypy src` (introduced with the package in issue 001) |
| E2E | not applicable until issue 016 (Playwright, dashboard) |
| Dev server | `uv run psx-mcp` (stdio MCP server) |

Commands are established by issue 001 and must stay accurate; update this table when a command changes.

## Issue progress

| # | Issue file | Title | Status | Tests | Commit | Notes |
|---|---|---|---|---|---|---|
| 001 | `issues/001-bootstrap-get-quote.md` | Bootstrap project and `get_quote` vertical slice | in_progress | | | Started 2026-11-29 |
| 002 | `issues/002-symbol-resolution-search.md` | Symbol index and `search_symbol` | blocked | | | Blocked by 001 |
| 003 | `issues/003-polite-data-access-cache.md` | TTL cache and polite HTTP | blocked | | | Blocked by 001 |
| 004 | `issues/004-sector-taxonomy-list-sectors.md` | Sector taxonomy and `list_sectors` | blocked | | | Blocked by 001 |
| 005 | `issues/005-sector-performance.md` | `get_sector_performance` | blocked | | | Blocked by 004 |
| 006 | `issues/006-company-financials.md` | `get_company_financials` | blocked | | | Blocked by 001 |
| 007 | `issues/007-pdf-financial-parser.md` | PDF financial parser | blocked | | | Blocked by 006 |
| 008 | `issues/008-reliability-harness-results-json.md` | Reliability harness and results JSON | blocked | | | Blocked by 005 |
| 009 | `issues/009-live-scheduled-suite.md` | Live scheduled suite | blocked | | | Blocked by 003 |
| 010 | `issues/010-source-tos-quota-gate.md` | Source ToS and quota gate (HITL) | todo | | | Can start immediately; requires human decisions |
| 011 | `issues/011-tool-use-eval-harness.md` | Tool-use eval harness | blocked | | | Blocked by 002 |
| 012 | `issues/012-pypi-packaging-uvx.md` | PyPI packaging and `uvx` | blocked | | | Blocked by 001 |
| 013 | `issues/013-docker-streamable-http-deploy.md` | Docker and Streamable HTTP deploy | blocked | | | Blocked by 001 |
| 014 | `issues/014-nextjs-status-dashboard.md` | Next.js status dashboard | blocked | | | Blocked by 008 |
| 015 | `issues/015-psx-agent-chat-proxy.md` | PSX Agent chat and server proxy | blocked | | | Blocked by 013 |
| 016 | `issues/016-playwright-e2e-ci.md` | Playwright E2E and CI | blocked | | | Blocked by 014 |
| 017 | `issues/017-v1-hardening-release.md` | v1.0 hardening and release | blocked | | | Blocked by 009 |

Status values: `todo`, `in_progress`, `done`, `blocked`.

## Current

- Current issue: 001
- Next issue: 002
- Started: 2026-11-29

## Decisions & blockers

- 2026-11-29 — Repo `furqaniq/psx-mcp-harness`, public, created via Composio (GitHub account `furqaniq`). Public chosen for free GitHub Actions and portfolio review, per the PRD.
- 2026-11-29 — `uv` 0.13.10 installed to `~/.local/bin` (official installer, no sudo) because issue 001 requires `uv run`/pyproject.
- 2026-11-29 — Each issue is implemented by a dedicated subagent. The orchestrator owns `spine.md`, git state, and the approval gate; the subagent owns one issue's TDD, de-slop, and verification.
- 2026-11-29 — Commit directly to `main` (no feature branches), one issue per commit series.
- 2026-11-29 — Open gate (issue 010): scraping ToS and Gemini free-tier quotas must be confirmed before production reliance and unattended schedules.

## Session log

| Date | Issue | Result | Commit | Notes |
|---|---|---|---|---|
| 2026-11-29 | — | setup | `52bc90b` | Preflight, repo created and pushed, scaffold committed |
| 2026-11-29 | 001 | in_progress | — | Subagent implementing the quote vertical slice |
