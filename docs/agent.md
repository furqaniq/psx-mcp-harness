# PSX Agent

The PSX Agent is a single-window, multi-turn chat on the dashboard's `/agent`
page. Each answer is preceded by the tool call that produced it — tool name,
JSON arguments, latency and cache state — plus a validated-data slip with the
source, as-of timestamp and disclaimer. If a tool or the model fails, the turn
shows a typed reason instead of going silent.

## Architecture

```text
browser (React state only)
  │  POST { question, history }
  ▼
Next.js route handler  /api/agent  (Node runtime, stateless)
  │  1. validate the request
  │  2. read server-only configuration
  │  3. connect to MCP, list tools
  │  4. Gemini picks a tool (first call forced, temperature 0)
  │  5. call the MCP tool, validate { ok: boolean, meta, ... }
  │  6. feed the payload back as a functionResponse
  │  7. return the answer + tool-call trace + summary slips
  ▼
PSX MCP server  (Streamable HTTP at /mcp)
```

The browser never talks to Gemini or the MCP server directly, and never holds a
Gemini key or MCP auth token. The route is stateless: conversation history is
sent with each request from the page's in-memory React state.

The model loop allows at most three model rounds per request. A normal question
uses one forced tool call and one answer; the extra rounds exist for tool
selection or a follow-up call, not for unbounded agent loops.

## Environment

All variables are server-only and are read per request (not at module load), so
`next build` works without secrets. See `dashboard/.env.example`.

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `GEMINI_API_KEY` | yes | — | Gemini API key used only by the route handler. |
| `PSX_MCP_URL` | yes | — | Full MCP endpoint, including `/mcp`, e.g. `http://127.0.0.1:8000/mcp`. |
| `PSX_MCP_AUTH_TOKEN` | no | — | Sent as `Authorization: Bearer …` to the MCP endpoint. |
| `PSX_AGENT_MODEL` | no | `gemini-3.5-flash-lite` | Gemini model id. |
| `PSX_AGENT_TIMEOUT_MS` | no | `45000` | Overall request deadline in milliseconds. |

Do not prefix any of these with `NEXT_PUBLIC_`. The configuration module starts
with `import "server-only"`, so importing it from a Client Component fails the
build.

## Request and response contract

Request body:

```json
{
  "question": "What is the P/E ratio for HBL?",
  "history": [
    { "role": "user", "content": "earlier question" },
    { "role": "assistant", "content": "earlier answer" }
  ]
}
```

Validation: `question` is required, trimmed, non-empty and at most 1,000
characters; `history` is optional, at most 10 entries, each with role `user` or
`assistant` and content at most 4,000 characters. Malformed JSON or an oversized
body returns a typed `invalid_request`.

Success (`HTTP 200`):

```json
{
  "ok": true,
  "turn": {
    "answer": "HBL trades at a P/E of about 5.30.",
    "toolCalls": [
      {
        "name": "get_company_financials",
        "arguments": { "symbol": "HBL" },
        "latencyMs": 418,
        "cache": "hit",
        "status": "ok"
      }
    ],
    "results": [
      {
        "tool": "get_company_financials",
        "title": "Habib Bank Limited (HBL)",
        "rows": [{ "label": "P/E (TTM)", "value": "5.30" }],
        "source": "PSX Data Portal",
        "sourceUrl": "https://dps.psx.com.pk",
        "dataTimestamp": "2026-11-24T00:00:00Z",
        "disclaimer": "Not investment advice. Data may be delayed…"
      }
    ]
  },
  "meta": {
    "source": "PSX Data Portal",
    "sourceUrl": "https://dps.psx.com.pk",
    "dataTimestamp": "2026-11-24T00:00:00Z",
    "disclaimer": "Not investment advice. Data may be delayed…"
  }
}
```

Failure (always JSON, with a sensible HTTP status):

```json
{
  "ok": false,
  "error": { "kind": "unknown_symbol", "message": "get_quote: Unknown symbol NOPE." },
  "toolCalls": [],
  "results": []
}
```

| Kind | Status | Meaning |
|---|---|---|
| `invalid_request` | 400 | Malformed JSON, invalid fields, or oversized input. |
| `rate_limited` | 429 | Gemini returned a 429 / quota exhaustion. |
| `timeout` | 504 | The overall deadline or MCP connect deadline expired. |
| `not_configured` | 503 | `GEMINI_API_KEY` or `PSX_MCP_URL` is missing or invalid. |
| `mcp_error` | 502 | MCP connect, `listTools`, or tool call failed. |
| `model_error` | 502 | Gemini failed, returned no content, an empty answer, or exceeded the tool-round bound. |
| `invalid_payload` | 502 | A tool result was not JSON or lacked a boolean `ok`. |
| `unknown_symbol`, `unknown_sector`, `tool_error`, … | 502 | The tool itself returned `ok: false` and its typed `error.kind` is passed through. |

`cache` is derived from `meta.cache.status` (`hit`, `miss`, `stale`) and is
`n/a` when metadata is absent. Summaries are human-readable: quote (symbol/name,
price, change, change %, OHLC, volume, as-of, source), financials (symbol, EPS
TTM, latest-quarter EPS, P/E, market cap, sector, source), sector performance
(sector, advancers/decliners/unchanged, top gainers/losers, total volume,
source), search (query, count, top matches) and sector list (count, sectors).

## Security and no secrets

- The Gemini key and MCP token are read only in `dashboard/lib/agent-config.ts`
  and used only in server modules.
- Every returned error message is redacted for the key and token before it is
  serialized. The route does not log either value.
- `npm run check:no-secrets` scans `app/`, `components/` and `lib/` for
  `GEMINI_API_KEY`, `PSX_MCP_AUTH_TOKEN`, `NEXT_PUBLIC_`, `API_KEY`, `SECRET`
  and `TOKEN`. Explicit `import "server-only"` modules are the only exception.
  After a build the script also scans `.next/static` for env names, Google API
  key literals and private-key blocks.
- The transcript contains only question text, tool summaries and answers. It is
  held in React state for the current page session and is not written to
  `localStorage`, `sessionStorage`, cookies, a database or a server session.
  Reload starts empty; Clear returns to the empty state without a page reload.

## Local development

Run the MCP server over Streamable HTTP and the dashboard in separate terminals:

```bash
# terminal 1 — MCP on http://127.0.0.1:8000/mcp
PSX_MCP_TRANSPORT=http PSX_MCP_PORT=8000 uv run psx-mcp

# terminal 2 — dashboard
cp dashboard/.env.example dashboard/.env.local   # fill in GEMINI_API_KEY
PSX_MCP_URL=http://127.0.0.1:8000/mcp npm --prefix dashboard run dev
```

Open <http://localhost:3000/agent>. `dashboard/.env.local` is ignored by git. If
the MCP server runs on another port or host, set `PSX_MCP_URL` to its full
`/mcp` endpoint. `curl http://127.0.0.1:8000/health` confirms the server is up.

For a production-mode check:

```bash
npm --prefix dashboard run build
npm --prefix dashboard run start
```

## Vercel notes

- Set the project root to `dashboard`, build command `npm run build`, install
  command `npm ci`.
- Add `GEMINI_API_KEY` and a public `PSX_MCP_URL` (and `PSX_MCP_AUTH_TOKEN` if
  the endpoint requires it) as server-side environment variables. Do not add a
  `NEXT_PUBLIC_` variant.
- `PSX_MCP_URL` must be reachable from Vercel's Node functions; a server running
  on your laptop at `127.0.0.1` is not reachable. Use the deployed Streamable
  HTTP endpoint, e.g. `https://<service>/mcp`.
- `/api/agent` uses the Node runtime, is dynamic (`no-store`) and declares a
  60-second route duration so the 45-second default budget fits. Free-tier cold
  starts can add several seconds to the first request.
- No deployment is performed by this repository; these are configuration notes
  only.

## Known limitations

- No authentication or per-user rate limiting yet. The public route relies on
  Gemini quota and the MCP host's limits.
- Free-tier Gemini quota can return `rate_limited`; free-tier MCP hosts can cold
  start or time out.
- A normal prompt resolves with one tool round; the loop cap is three rounds,
  after which the route returns `model_error` rather than guessing.
- The browser transcript is per-session and in-memory only; there is no
  persistent history or cross-session memory.
- Tool traces are human-readable summaries (name, arguments, latency, cache),
  not raw MCP wire logs.
- Live data is delayed and best-effort; every slip carries the source and the
  not-investment-advice disclaimer.
