## Parent PRD

`issues/prd.md`

## What to build

Add the Playwright E2E harness for the dashboard. Cover status rendering, missing-results empty state, the agent happy path, tool-call-before-response ordering, transcript accumulation, clear/reset, error surfacing, and a network assertion that no Gemini key or MCP token appears in browser-visible traffic. Run headless against a served build in its own GitHub Actions job (PRD 8.3; Test Case Catalog 16.4; User stories 50–52, 68).

## Acceptance criteria

- [ ] Playwright specs cover status-page rendering and the missing-results empty state.
- [ ] The agent spec asserts the order: user turn → tool-call trace → response.
- [ ] A second query appends a turn; clear resets; a server error renders a visible message.
- [ ] The network assertion fails if a Gemini key or MCP token appears in browser-visible requests or responses.
- [ ] Playwright runs headless against a locally served or deployed build.
- [ ] A dedicated GitHub Actions job fails independently of the Python harness jobs.
- [ ] Specs use role-based/page-object selectors rather than brittle CSS selectors.

## Blocked by

- Blocked by `issues/014-nextjs-status-dashboard.md`
- Blocked by `issues/015-psx-agent-chat-proxy.md`

## User stories addressed

- User story 35
- User story 50
- User story 51
- User story 52
- User story 68
