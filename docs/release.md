# Release checklist

This page is the repeatable v1.0 release checklist: the exact commands, the
results from the 2026-12-03 verification and release runs, and the external
blockers that still prevent publication and hosted deployment.

The repository does **not** create the tag, GitHub release, PyPI publication,
or hosted deployment without maintainer approval. Those are maintainer/orchestrator
actions.

## Verification environment

- Date: **2026-12-03**
- OS: Linux (x86_64)
- Python: **3.14.4** via `uv` **0.13.10**
- Node.js: **24.18.1**, npm **11.16.0**
- Version under test: **1.0.0**

## Offline checks (run in this order)

| # | Command | Result |
|---|---|---|
| 0 | `uv lock` | Resolved 98 packages; lock checked |
| 1 | `uv sync --frozen` | Installed `psx-mcp-harness==1.0.0` from the lockfile |
| 2 | `uv run pytest` | **336 passed, 4 deselected** in 21.15 s |
| 3 | `uv run pytest -m reliability` | **17 passed, 323 deselected** in 4.23 s |
| 4 | `uv build` | Built `psx_mcp_harness-1.0.0.tar.gz` and `psx_mcp_harness-1.0.0-py3-none-any.whl` |
| 5 | `uv run python scripts/verify_dist.py dist` | OK: metadata `psx-mcp-harness 1.0.0`, extra `eval`, 57 sdist entries |
| 6 | `uv venv /tmp/psx-smoke-1.0.0` then `uv pip install --python /tmp/psx-smoke-1.0.0/bin/python dist/psx_mcp_harness-1.0.0-py3-none-any.whl` then `uv run python scripts/smoke_stdio.py /tmp/psx-smoke-1.0.0/bin/psx-mcp` | OK: `serverInfo.version` **1.0.0**, five tools, 36 sectors, `search_symbol` resolved OGDC |
| 7 | `npm --prefix dashboard test` | **73 passed** (7 files) in 0.8 s |
| 8 | `npm --prefix dashboard run typecheck` | Passed (`tsc --noEmit`) |
| 9 | `npm --prefix dashboard run build` | Passed (Next.js 16 production build; `/`, `/agent`, `/api/agent`) |
| 10 | `npm --prefix dashboard run check:no-secrets` | Passed: no secret-bearing identifiers in `app/`, `components/`, `lib/`, or `.next/static` |
| 11 | `cd dashboard && node scripts/smoke-dashboard.mjs` | Passed: `/` and `/agent` returned HTTP 200 |
| 12 | `npm --prefix dashboard run test:e2e` | **8 passed** in 11.1 s |
| 13 | `git diff --check` | Clean |
| 14 | `git status --short --untracked-files=all` | Only the intended source/docs/version files (plus the orchestrator-owned `spine.md`); no build artifacts, temp dirs, or env files |

The hardening suite added in this release is `tests/test_hardening.py` (4 tests):
40 concurrent identical quote calls coalesce to one source load and then hit
the cache; 40 concurrent calls after TTL expiry perform one outage attempt and
all receive the stale quote; a 429 → 429 → 200 company-page sequence under
concurrent calls makes exactly three HTTP attempts with delays `[0.25, 0.5]`
and then serves the later call from cache; and a direct cache test proves
concurrent loads coalesce before and after expiry.

`scripts/release_check.py` wraps steps 0–14 (plus the clean-venv smoke) and
prints the manual steps below. `--skip-e2e` is an explicit opt-out for a fast
local run; it never silently skips a failure.

## Release-run items

These were run on 2026-12-03 unless marked blocked.

| Item | Exact command | Status |
|---|---|---|
| Live suite (full KSE-100, real PSX) | `uv run pytest -m live --live-results results/live/history.json -s` | **Passed:** 4/4 cases, **100/100** attempted quotes (**100.0%**), 0 failed/skipped, 2 m 58 s; printed `coverage 100/100` and `cross-source drift 10/10`; new run appended to `results/live/history.json` |
| Tool-use eval (real Gemini) | `export GEMINI_API_KEY=...` then `uv run psx-eval --results results/eval/history.json --min-pass-rate 0.9` | **Passed the 0.9 gate:** 9/10 (90.0%), 1 failed; `quote.mcb` still selects `search_symbol` (`wrong_tool`, `missing_arg`, `unexpected_arg`); new run appended to `results/eval/history.json` |
| Docker build | `docker build -t psx-mcp:release .` | **Passed:** image `psx-mcp:release` built from the multi-stage Dockerfile |
| Image verification | `uv run python scripts/verify_image.py psx-mcp:release` | **Passed:** `psx_mcp 1.0.0`; pytest, respx, google, playwright, mypy, ruff absent |
| Local HTTP smoke | `docker run -d --name psx-mcp-release -p 127.0.0.1:8765:8765 -e PORT=8765 psx-mcp:release` then `uv run python scripts/smoke_http.py http://127.0.0.1:8765` then `docker rm -f psx-mcp-release` | **Passed:** health `1.0.0`, five tools, schema parity with stdio, 36 sectors, OGDC resolved |
| Render deployment | Apply `render.yaml` in the Render dashboard, then `uv run python scripts/smoke_http.py https://<service>.onrender.com` | **Blocked:** no Render credentials |
| Vercel deployment | Set root `dashboard`, build `npm run build`, install `npm ci`, server-side `GEMINI_API_KEY`/`PSX_MCP_URL` | **Blocked:** no Vercel credentials |
| PyPI publish | Push an approved `v1.0.0` tag; `.github/workflows/publish.yml` builds and publishes with trusted publishing | **Blocked:** project does not exist (JSON API 404) and no trusted publisher/environment |
| Tag / GitHub release | `git tag v1.0.0 && git push origin v1.0.0` (only after the blocker clears and the maintainer approves) | **Not created** |

## External blockers

Record these in the release notes rather than working around them:

1. **PyPI project missing.** `https://pypi.org/pypi/psx-mcp-harness/json` returns
   **404** (checked 2026-12-03). The name is not registered, and no trusted
   publisher or `pypi` environment exists. The artifacts build and verify
   locally, but `uvx psx-mcp-harness==1.0.0` cannot resolve until the release
   owner creates the project and configures trusted publishing.
2. **No hosted credentials.** No Render or Vercel account/credentials are
   available in this repository. `render.yaml`, the Docker image, and the
   Streamable HTTP path are verified locally/CI; the actual hosted services and
   hosted smoke test are not.
3. **Scheduled live/eval credentials are not in GitHub.** The local release run
   used real PSX network access and the ignored local `GEMINI_API_KEY`; the
   scheduled eval workflow still needs the `GEMINI_API_KEY` repository secret
   and the AI Studio quota review before it can run unattended.
4. **Tag must not trigger a failing publish.** Do not push `v1.0.0` until
   blocker 1 is cleared. Tag/publish approval belongs to the maintainer.

## Release procedure once the blockers clear

1. Run `uv run python scripts/release_check.py` and confirm every offline step
   passes.
2. Run the live suite and eval from the release-run table; record their
   histories and the printed coverage/pass-rate summaries.
3. Build and verify the Docker image; run the local HTTP smoke.
4. Deploy the server (Render Blueprint) and dashboard (Vercel); run the hosted
   HTTP smoke and a manual agent smoke.
5. Create the PyPI project and trusted publisher (`Owner: furqaniq`,
   `Repository: psx-mcp-harness`, `Workflow: publish.yml`,
   `Environment: pypi`).
6. Commit the final version/docs, push `main`, and confirm CI is green.
7. With maintainer approval, tag `v1.0.0` (matching `project.version`), push the
   tag, and verify the wheel on PyPI.
8. Create the GitHub release from the tag using `CHANGELOG.md` and the recorded
   harness results. Do not claim a hosted deployment unless the smoke test ran
   against it.

## Rollback

If a publish or deploy fails after the tag exists, do not move the tag. Fix
forward in a new patch version (for example `1.0.1`) or, if nothing was
published, delete the tag only with maintainer approval.
