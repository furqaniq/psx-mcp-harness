# PSX MCP dashboard

A standalone Next.js 16 app with two views: a server-rendered status page that
reads the committed reliability and tool-use eval histories, and the PSX Agent
conversation view backed by a server-side route that proxies Gemini and MCP
calls. There is no database, and no secret-bearing request is made from the
browser.

## Requirements

- Node.js 22.12 or newer (CI uses Node 22)
- npm

## Commands

Run from `dashboard/` (or use `npm --prefix dashboard <script>` from the repo
root).

| Purpose | Command |
|---|---|
| Install dependencies | `npm ci` |
| Start the development server | `npm run dev` |
| Build for production | `npm run build` |
| Serve the production build | `npm run start` |
| Run the unit tests | `npm test` |
| Type-check | `npm run typecheck` |
| Scan source and built bundles for secret identifiers | `npm run check:no-secrets` |
| Smoke-test a built server | `node scripts/smoke-dashboard.mjs` |
| Build the two E2E servers | `npm run prepare:e2e` |
| Run the Playwright E2E suite | `npm run test:e2e` |
| Run Playwright in UI mode | `npm run test:e2e:ui` |

`npm run dev` serves <http://localhost:3000>. The status page is `/`; the PSX
Agent is `/agent`. The smoke script picks a free port unless `DASHBOARD_PORT` is
set, starts `next start`, asserts both pages return 200 (the status headings and
a pass count or empty state, plus the agent empty state), then stops the server.

## E2E

`npm run test:e2e` prepares two throwaway production builds in OS temp
directories, starts them on ports 3100 (fixture-backed) and 3101
(missing-results), and runs the Playwright specs headless in Chromium. The
build copies symlink `node_modules`; the real dashboard tree and the tracked
`next-env.d.ts`/`tsconfig.json` are never rewritten. Install Chromium once with
`npx playwright install chromium` (add `--with-deps` on Linux CI).

- `e2e/status.spec.ts` — frozen fixture counts, degraded status, prompt failure
  detail.
- `e2e/empty.spec.ts` — both empty states, unknown status, regeneration
  commands.
- `e2e/agent.spec.ts` — mocked `/api/agent`; user turn, pending status,
  tool-call → validated-data → answer order, second turn, clear, typed failure.
- `e2e/secrets.spec.ts` — all browser URLs/headers/bodies and a direct offline
  proxy POST, asserting no placeholder credential, API-key literal, private key,
  or `Authorization` header.

Fixtures live in `e2e/fixtures/`; page objects in `e2e/pages/`. See
[`../docs/e2e.md`](../docs/e2e.md) for the full contract, CI workflow, and
limitations.

## PSX Agent

`/agent` is a single-window, multi-turn chat. A submitted question appends a
user turn and a pending indicator, then resolves to a tool-call trace (name,
JSON arguments, latency, cache state), one or more validated-data slips
(human-readable rows, source, as-of, disclaimer) and finally the answer.
Earlier turns remain visible; Clear returns to the empty state without a page
reload. Failed calls render as an assistant turn with a typed reason.

Transcript state lives only in React for the current page session: no
`localStorage`, `sessionStorage`, cookie, database or server session. Reloading
starts fresh.

The browser posts `{ question, history }` to `POST /api/agent` (Node runtime,
`no-store`). That route validates the request, connects to the MCP endpoint,
runs at most three Gemini tool rounds, and returns either a typed success body
or a typed failure body. The Gemini key and MCP token stay in
`lib/agent-config.ts`, which starts with `import "server-only"`.

Environment variables (see `.env.example`):

| Variable | Required | Default |
|---|---|---|
| `GEMINI_API_KEY` | yes | — |
| `PSX_MCP_URL` | yes | — (full endpoint, e.g. `http://127.0.0.1:8000/mcp`) |
| `PSX_MCP_AUTH_TOKEN` | no | — |
| `PSX_AGENT_MODEL` | no | `gemini-3.5-flash-lite` |
| `PSX_AGENT_TIMEOUT_MS` | no | `45000` |

Local run:

```bash
# terminal 1
PSX_MCP_TRANSPORT=http PSX_MCP_PORT=8000 uv run psx-mcp

# terminal 2
cp .env.example .env.local   # fill in GEMINI_API_KEY
PSX_MCP_URL=http://127.0.0.1:8000/mcp npm run dev
```

See [`../docs/agent.md`](../docs/agent.md) for the full request/response contract,
error kinds, security notes, Vercel configuration and limitations.

## Where results come from

The loader resolves one results directory in this order:

1. `DASHBOARD_RESULTS_DIR` — absolute, or relative to the current working
   directory (normally `dashboard/`).
2. `<repo-root>/results/` — `path.resolve(process.cwd(), "..", "results")` when
   running inside `dashboard/`.
3. `dashboard/results/` — a local copy, when present.

It then reads exactly:

- `reliability/history.json` (`"harness": "reliability"`)
- `eval/history.json` (`"harness": "eval"`)

The page is prerendered at build time, so a production build embeds the results
that were present when `npm run build` ran. Rebuild after the JSON changes. The
development server reads the files again on each request, so `npm run dev`
reflects edits without a restart.

`DASHBOARD_RESULTS_DIR` is useful for hosts that only upload the `dashboard/`
directory:

```bash
DASHBOARD_RESULTS_DIR=/srv/psx-results npm run build
```

## Empty and invalid results

A missing file, unreadable JSON, wrong `harness`, wrong `schema_version`, or a
run with a malformed summary or case array renders a per-harness empty state. It
never throws and never invents a run. The state shows the expected file path and
the command that regenerates it:

```bash
uv run pytest -m reliability --reliability-results results/reliability/history.json
uv run psx-eval --results results/eval/history.json
```

A file with `"runs": []` is valid but also renders the empty state. When either
harness has no usable latest run, the overall status is `unknown`; any failures
in the latest runs make it `degraded`.

## No secrets

The status view reads local JSON at build time and ships static HTML. The agent
view's `/api/agent` route is the only dynamic surface; it reads `GEMINI_API_KEY`
and `PSX_MCP_AUTH_TOKEN` only inside `lib/agent-config.ts`, which starts with
`import "server-only"`, and uses them only in server modules. Neither value is
returned to the browser, logged, or referenced by a Client Component, and the
route redacts both from error messages.

`npm run check:no-secrets` scans `app/`, `components/` and `lib/` for
`NEXT_PUBLIC_`, `GEMINI_API_KEY`, `PSX_MCP_AUTH_TOKEN`, `API_KEY`, `SECRET` and
`TOKEN`. Explicit server-only modules may name their own environment keys; the
Next.js build rejects those modules in a Client Component. After `npm run build`
the script also scans `.next/static` for env names, Google API key literals and
private-key blocks. It prints file names and pattern names, never values.

## Deployment

The app is designed for a free-tier Next host such as Vercel, but no deployment
is performed by this repository's CI. A Vercel project should set:

- **Root directory:** `dashboard`
- **Build command:** `npm run build`
- **Install command:** `npm ci`

Add `GEMINI_API_KEY`, a public `PSX_MCP_URL` (full `/mcp` endpoint), and
optionally `PSX_MCP_AUTH_TOKEN`, `PSX_AGENT_MODEL` and `PSX_AGENT_TIMEOUT_MS` as
server-side environment variables. Do not use a `NEXT_PUBLIC_` variant. The MCP
URL must be reachable from the host (a laptop's `127.0.0.1` is not). The agent
route uses the Node runtime and is dynamic.

The results must be in the build context. When the repository root is available
to the build, the default `../results` lookup works. If the host uploads only
`dashboard/`, either mount the results directory and set `DASHBOARD_RESULTS_DIR`
to that path, or copy the files before building:

```bash
cp -R ../results ./results
npm run build
```

## Layout

- `app/` — App Router layout, status page (`/`), agent page (`/agent`),
  `POST /api/agent`, global styles, icon, and theme boot script.
- `components/` — shared shell/sidebar, server-rendered status sections, the
  theme toggle, the client-side agent chat and its server-renderable view.
- `lib/results.ts` — results path resolution, schema validation, normalization,
  and formatting helpers.
- `lib/agent-*.ts` — agent contract, chat reducer, payload summaries, model/tool
  loop, server-only config, MCP/Gemini adapters, runner and route validation.
- `scripts/` — production status smoke test, no-secrets scan, and the E2E build
  preparation.
- `e2e/` — Playwright specs, frozen results fixtures, typed mocked agent
  bodies, and page objects.
- `playwright.config.ts` — the `main`/`empty` Chromium projects and their
  `next start` servers.
- `.env.example` — empty server-only placeholders for the agent route.
