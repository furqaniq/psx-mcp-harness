# Dashboard E2E (Playwright)

The dashboard has a deterministic Playwright suite that runs headless against
two production builds. It covers the status view, the missing-results empty
state, the PSX Agent conversation contract, and a network assertion that no
server credential reaches the browser.

The suite is independent of the Python harness jobs: a dashboard regression
fails the `e2e` workflow without blocking or masking reliability, eval, or live
results.

## What is covered

| Spec | Project | Assertions |
|---|---|---|
| `e2e/status.spec.ts` | `main` | Fixture history renders: heading, `Overall status: degraded`, `17 passed · 0 failed`, `9 passed · 1 failed`, then `quote.mcb` and `wrong_tool` inside **Prompt results**. |
| `e2e/empty.spec.ts` | `empty` | Both missing-results states, `Overall status: unknown`, and the two regeneration commands. |
| `e2e/agent.spec.ts` | `main` | Pending user turn and `Agent working`; trace → validated data → answer order; tool name, arguments, `418 ms · hit`; a second question appends a turn; Clear resets without reloading; a typed `unknown_symbol` failure renders an `Agent failure` status and no answer. |
| `e2e/secrets.spec.ts` | `main` | Every URL, request header, and text response body served for `/` and `/agent` omits the placeholder credentials, Google API key literals, and private-key blocks; no request carries `Authorization`; a direct `POST /api/agent` fails offline as a typed `mcp_error` without echoing credentials. |

The agent specs intercept `POST **/api/agent` in the browser, so no live Gemini
or MCP call is made. Responses are typed against `AgentResponseBody` in
`e2e/fixtures/agent-responses.ts`; a contract change breaks type-checking
rather than silently drifting from the UI.

The status specs never read the moving committed histories. They read a frozen
one-run copy in `e2e/fixtures/results/`, taken from the latest committed
reliability and eval runs. The status page is still built at build time, so the
fixture directory is supplied through `DASHBOARD_RESULTS_DIR` only for the E2E
build copy.

## Two production builds in temp copies

Next.js rewrites `next-env.d.ts` and `tsconfig.json` when `distDir` changes, so
the suite never points the real dashboard at a custom dist directory. Instead,
`scripts/prepare-e2e.mjs`:

1. Creates or cleans two OS temp directories:
   - `<tmp>/psx-mcp-e2e-main`
   - `<tmp>/psx-mcp-e2e-empty`
2. Copies the dashboard source, excluding `node_modules`, `.next`, `e2e`,
   `playwright-report`, `test-results`, `scripts`, the incremental
   `tsconfig.tsbuildinfo`, and any local `.env`/`.env.local` (only
   `.env.example` is copied).
3. Symlinks the installed `node_modules` from `dashboard/`.
4. Runs a standard `next build --webpack` in each copy. (Turbopack refuses to
   resolve `next` through a `node_modules` symlink outside its workspace root;
   the bundled webpack builder follows the symlink and still emits a normal
   production `.next` build.)
   - **main** with `DASHBOARD_RESULTS_DIR=<absolute dashboard/e2e/fixtures/results>`
   - **empty** with `DASHBOARD_RESULTS_DIR=<absolute empty temp results dir>`

Nothing is written inside the repository, and no tracked Next.js file changes.

Playwright starts both servers from those copies:

| Project | URL | Source |
|---|---|---|
| `main` | <http://127.0.0.1:3100> | fixture-backed build |
| `empty` | <http://127.0.0.1:3101> | empty-results build |

The main server receives only dummy, non-secret values
(`GEMINI_API_KEY=e2e-placeholder-gemini-key`,
`PSX_MCP_AUTH_TOKEN=e2e-placeholder-mcp-token`), an unreachable
`PSX_MCP_URL=http://127.0.0.1:9/mcp`, and a 2-second agent timeout. The empty
server needs only telemetry disabled.

The server commands are run with `reuseExistingServer: !process.env.CI`, so a
local rerun can attach to servers that are already up; CI always starts fresh.

## Running locally

From `dashboard/`:

```bash
npm install
npx playwright install chromium   # first run only; add --with-deps on Linux CI
npm run test:e2e
```

`npm run test:e2e` runs `scripts/prepare-e2e.mjs` first (two builds) and then
`playwright test`. To rebuild the temp servers without running tests:

```bash
npm run prepare:e2e
```

Other useful commands (the direct Playwright commands assume
`npm run prepare:e2e` has already built the two temp servers; `test:e2e:ui`
prepares them automatically):

```bash
npm run test:e2e:ui        # prepare builds, then Playwright UI mode
npm run prepare:e2e        # build both temp servers only
npx playwright test --project=main
npx playwright test --project=empty
npx playwright test e2e/agent.spec.ts
```

Traces are recorded on the first retry; screenshots are saved on failure.
Reports and test output go to the gitignored `playwright-report/` and
`test-results/` directories.

## No-secrets assertion

`secrets.spec.ts` records every browser request URL, all request headers, and
every text/JSON/JavaScript response body while visiting `/` and `/agent`. It
fails if any of the following appears:

- the dummy Gemini key or MCP token (the only values configured on the server),
- a Google API key literal (`AIza…`),
- a private-key block,
- an `Authorization` request header.

It also calls `POST /api/agent` directly through Playwright's `request` fixture.
The server has dummy credentials and an unreachable MCP endpoint, so the
expected result is HTTP 502 with a typed `mcp_error` body. That body must not
contain either placeholder or an API-key literal.

The suite never prints real secrets. On a developer machine, if the shell has a
real `GEMINI_API_KEY`, the main web server still overrides it with the dummy
value, and the agent POST fails at the unreachable MCP endpoint before any model
call.

## CI

[`.github/workflows/e2e.yml`](../.github/workflows/e2e.yml) runs independently
of the Python workflows on pushes to `main` and on pull requests:

1. Check out with `contents: read`.
2. Set up Node 22 with the `dashboard/package-lock.json` npm cache.
3. `npm ci`.
4. `npx playwright install --with-deps chromium`.
5. `npm run test:e2e`.
6. Upload `dashboard/playwright-report` if the job fails.

The job has a 20-minute timeout, uses no GitHub secrets, and makes no live
Gemini or MCP requests.

## Limitations

- The agent tests verify the **browser/UI contract** against mocked API bodies.
  They do not exercise the live `/api/agent` → Gemini → MCP path; that remains a
  manual or deploy smoke check.
- The status fixture is a frozen snapshot. Refresh it from the latest committed
  runs when the results schema changes or when the displayed contract needs new
  coverage.
- The no-secrets test checks browser-visible traffic and the offline proxy
  response. It is not a substitute for the source/bundle scan in
  `npm run check:no-secrets`.
- Two production builds run on every E2E invocation, so the suite is slower
  than Vitest. `reuseExistingServer` keeps local reruns tolerable, but CI pays
  the full build cost once per job.
