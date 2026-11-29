## Parent PRD

`issues/prd.md`

## What to build

Establish the Python project skeleton and ship the first complete vertical slice: `get_quote(symbol)` over stdio MCP. Include `uv`/pyproject setup, package layout, FastMCP server entrypoint, a PSX Data Portal JSON source client behind a narrow interface, Pydantic domain models for the quote and response envelope, a typed error taxonomy, timestamp/source/disclaimer metadata, and a recorded-fixture test driven through FastMCP's in-process client.

This slice establishes the contracts every later tool reuses: the MCP tool layer, data access boundary, domain models, response envelope, freshness disclosure, and error model (PRD Implementation Decisions; Interface and contract decisions).

## Acceptance criteria

- [ ] `uv run` starts a FastMCP server over stdio exposing `get_quote(symbol)` with a documented input/output schema.
- [ ] A successful quote includes price, change, % change, OHLC, volume, data timestamp, source reference, and the disclaimer flag.
- [ ] Unknown symbol, source-unavailable, and parse-failure paths return typed errors with machine-readable kinds — never a defaulted or fabricated value.
- [ ] The source client is isolated behind a narrow interface; raw source shapes never leak into tool output.
- [ ] A committed fixture replays a real PSX response; an in-process FastMCP client test asserts schema and metadata without network access.
- [ ] `ruff` and `pytest` run clean, and the README documents local development commands.

## Blocked by

None - can start immediately.

## User stories addressed

- User story 1
- User story 2
- User story 3
- User story 4
- User story 12
- User story 13
- User story 17
- User story 20
- User story 26
- User story 30
- User story 33
