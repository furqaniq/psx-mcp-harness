## Parent PRD

`issues/prd.md`

## What to build

Build the PSX Agent conversation view and its server-side proxy. Implement a single-window, multi-turn chat: user turn, pending indicator, tool-call trace (tool name, arguments, latency, cache state) before the validated response, transcript accumulation, auto-scroll, clear/reset, and failed calls rendered as an assistant turn with a typed reason. The route handler runs the model/tool loop against the hosted MCP server and keeps the Gemini key and MCP auth token server-side (PRD PSX Agent chat module; Agent conversation contract; Secret-handling contract).

## Acceptance criteria

- [ ] A submitted question appends a user turn, then a pending indicator, then a tool-call trace, then a response.
- [ ] The tool-call trace shows tool name, arguments, latency, and cache state before the answer.
- [ ] Earlier turns remain visible; a second question appends rather than replaces.
- [ ] Clear resets to the empty state without reloading the page.
- [ ] Failed tool calls render as an assistant turn with a clear typed reason.
- [ ] The route handler proxies Gemini/MCP calls server-side; no key or token reaches the browser.
- [ ] Transcript state is per-session and in-memory only.

## Blocked by

- Blocked by `issues/013-docker-streamable-http-deploy.md`
- Blocked by `issues/014-nextjs-status-dashboard.md`

## User stories addressed

- User story 45
- User story 46
- User story 47
- User story 48
- User story 49
- User story 61
- User story 62
- User story 63
- User story 64
- User story 65
- User story 66
- User story 67
