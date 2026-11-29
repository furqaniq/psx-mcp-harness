## Parent PRD

`issues/prd.md`

## What to build

Containerize and deploy the MCP server over Streamable HTTP. Add a multi-stage Dockerfile for the server only, keep the production image free of test-only dependencies, support Streamable HTTP with the same tool schemas as stdio, add a health/readiness endpoint, commit Render or Railway deploy configuration, and smoke-test the hosted endpoint. Document free-tier cold-start expectations (PRD Stack 11.4; Milestone v0.4; User stories 21–22, 59–60).

## Acceptance criteria

- [ ] A multi-stage Dockerfile builds a single production image for the MCP server.
- [ ] The image excludes pytest, respx, google-genai, playwright, and other test-only dependencies.
- [ ] The server supports Streamable HTTP with the same tool schemas as stdio.
- [ ] A health/readiness endpoint exists for the host.
- [ ] Deploy configuration for Render or Railway is committed and documented.
- [ ] A smoke test connects to the hosted endpoint and lists/calls a tool.
- [ ] The README notes free-tier sleep/cold-start behavior.

## Blocked by

- Blocked by `issues/001-bootstrap-get-quote.md`
- Blocked by `issues/012-pypi-packaging-uvx.md`

## User stories addressed

- User story 15
- User story 21
- User story 22
- User story 55
- User story 59
- User story 60
