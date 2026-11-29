## Parent PRD

`issues/prd.md`

## What to build

Make the server installable from PyPI and runnable via `uvx`. Configure `pyproject.toml` for a publishable `psx-mcp` package with a console entrypoint, add a build/publish GitHub Actions workflow, smoke-test `uvx psx-mcp` against the stdio server, and document the local install path in the README (PRD Stack 11.1; Milestone v0.4; User story 55).

## Acceptance criteria

- [ ] `uv build` produces a wheel and sdist containing the server package and entrypoint.
- [ ] `uvx psx-mcp` (or the published equivalent) starts the stdio server and lists its tools.
- [ ] The version comes from package metadata and is exposed by the server.
- [ ] A GitHub Actions publish workflow (tag or manual) builds and publishes to PyPI.
- [ ] The README documents the `uvx` install and a sample MCP client configuration.
- [ ] The production package excludes test-only dependencies.

## Blocked by

- Blocked by `issues/001-bootstrap-get-quote.md`

## User stories addressed

- User story 14
- User story 16
- User story 55
