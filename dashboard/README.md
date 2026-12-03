# PSX MCP status dashboard

A standalone Next.js 16 app that renders the committed reliability and
tool-use eval histories. It is a server-rendered status page: no database, no
client-side data fetching, and no secret-bearing calls.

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
| Scan source for secret identifiers | `npm run check:no-secrets` |
| Smoke-test a built server | `node scripts/smoke-dashboard.mjs` |

`npm run dev` serves <http://localhost:3000>. The smoke script picks a free port
unless `DASHBOARD_PORT` is set, starts `next start`, asserts the page returns 200
with the two harness headings and a pass count or empty state, then stops the
server.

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

The app reads local JSON at build time and ships static HTML. It has no API
routes, no environment secrets, and no `NEXT_PUBLIC_*` variables. The only
environment variable it understands is `DASHBOARD_RESULTS_DIR`, which changes
where the build reads files from and is not exposed to the browser.
`npm run check:no-secrets` scans `app/`, `components/`, and `lib/` for
`NEXT_PUBLIC_`, `GEMINI_API_KEY`, `API_KEY`, `SECRET`, and `TOKEN`.

## Deployment

The app is designed for a free-tier static/Next host such as Vercel, but no
deployment is performed by this repository's CI. A Vercel project should set:

- **Root directory:** `dashboard`
- **Build command:** `npm run build`
- **Install command:** `npm ci`

The results must be in the build context. When the repository root is available
to the build, the default `../results` lookup works. If the host uploads only
`dashboard/`, either mount the results directory and set `DASHBOARD_RESULTS_DIR`
to that path, or copy the files before building:

```bash
cp -R ../results ./results
npm run build
```

## Layout

- `app/` — App Router layout, status page, global styles, icon, and theme boot
  script (applies the saved or system theme before paint).
- `components/` — server-rendered dashboard sections, trend bars, case tables,
  and the small client-side theme toggle.
- `lib/results.ts` — results path resolution, schema validation, normalization,
  and formatting helpers.
- `scripts/` — production smoke test and the no-secrets scan.
