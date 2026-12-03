# Deployment

The project ships one production image for the MCP server and can also serve
the same process over Streamable HTTP. There is no separate harness image:
tests, fixtures, evals, and the dashboard stay outside the container.

## Architecture

`create_server()` builds one FastMCP registry with the five tools. Both
transports use that registry, so tool names, descriptions, and input schemas are
identical over stdio and HTTP:

- `psx-mcp` / `psx-mcp-harness` (`psx_mcp.server:main`) reads
  `PSX_MCP_TRANSPORT` and defaults to **stdio**. `uvx psx-mcp-harness` therefore
  keeps working for local clients.
- With `PSX_MCP_TRANSPORT=http` (or `streamable-http`), the same entry point
  binds a listener and serves MCP at `/mcp` with stateless HTTP. The container
  sets this variable.
- `psx_mcp.server:create_http_app` is a uvicorn factory for the same app. It is
  useful when running without Docker.

The production image installs only `project.dependencies` with
`--no-dev --no-editable`, so pytest, respx, google-genai, playwright, mypy,
ruff, and typing stubs are absent. FastMCP's declared server dependencies stay
installed; the image does not strip transitive runtime packages. In particular,
PyYAML is present because FastMCP's server extra requires it, not because the
project's `eval` extra was installed.

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `PSX_MCP_TRANSPORT` | `stdio` | `stdio` (default), or `http` / `streamable-http` / `streamable_http` |
| `PSX_MCP_HOST` | `0.0.0.0` | HTTP bind address |
| `PORT` | unset | Host-injected HTTP port; takes precedence over `PSX_MCP_PORT` |
| `PSX_MCP_PORT` | `8000` | HTTP port when `PORT` is not set |
| `PSX_MCP_FILING_ENRICHMENT` | unset | Opt-in PDF filing enrichment; see the README |
| `PSX_MCP_FILING_LOCAL_DIR` | unset | Local filing directory override; also enables enrichment |

Invalid ports (non-integer, outside 1–65535) and unsupported transports exit
with a clear message instead of starting a half-configured server. The
container's health check reads `PORT` too, so overriding the host port keeps the
readiness probe correct.

## Local Docker

```bash
docker build -t psx-mcp:local .
docker run --rm -p 8000:8000 psx-mcp:local
curl -fsS http://127.0.0.1:8000/health
```

The image is a multi-stage build: a `python:3.12-slim` builder installs the
locked runtime environment with `uv`, and a second `python:3.12-slim` stage
copies only `/app/.venv` and runs as the non-root `appuser`. `psx-mcp-harness`
is the `CMD`, and the built-in `HEALTHCHECK` uses `urllib.request` (no `curl`
dependency).

Run the image on a different port and smoke-test MCP over Streamable HTTP:

```bash
docker run -d --name psx-mcp -p 127.0.0.1:8765:8765 -e PORT=8765 psx-mcp:local
uv run python scripts/smoke_http.py http://127.0.0.1:8765
docker rm -f psx-mcp
```

`smoke_http.py` checks `/health`, lists the tools, compares names, descriptions,
and input schemas against the in-memory stdio registry, and calls only the two
offline tools (`list_sectors` and `search_symbol("OGDC")`). It never calls a
live quote, sector, or financials tool.

Verify the image contents:

```bash
uv run python scripts/verify_image.py psx-mcp:local
```

This runs a short Python check inside the image: `psx_mcp` must import, its
version must match `pyproject.toml`, and the test-only/eval-only modules must be
absent.

## Run without Docker

```bash
uv sync
PSX_MCP_TRANSPORT=http uv run uvicorn --factory psx_mcp.server:create_http_app \
  --host 127.0.0.1 --port 8765
uv run python scripts/smoke_http.py http://127.0.0.1:8765
```

`uv run psx-mcp` still speaks stdio by default. To use the console script in
HTTP mode:

```bash
PSX_MCP_TRANSPORT=http PORT=8765 uv run psx-mcp-harness
```

## Deploy on Render

`render.yaml` is a Render Blueprint:

```yaml
services:
  - type: web
    name: psx-mcp
    runtime: docker
    plan: free
    numInstances: 1
    dockerfilePath: ./Dockerfile
    dockerContext: .
    healthCheckPath: /health
    autoDeployTrigger: commit
    envVars:
      - key: PSX_MCP_TRANSPORT
        value: http
      - key: PSX_MCP_HOST
        value: 0.0.0.0
```

Render injects `PORT`; the blueprint does not hardcode it. The app binds
`PSX_MCP_HOST` (default `0.0.0.0`) and the injected `PORT`.

To finish the deployment, a maintainer with Render access must perform the one
external step:

1. Push this repository (including `render.yaml` and `Dockerfile`) to GitHub.
2. In the Render dashboard, choose **New → Blueprint**, connect the repository,
   and apply the Blueprint. Render builds the root `Dockerfile` and creates one
   free web service.
3. Wait for the health check to pass, then copy the service URL. The MCP
   endpoint is `https://<service>.onrender.com/mcp` and health is
   `https://<service>.onrender.com/health`.
4. Run the hosted smoke test:

   ```bash
   uv run python scripts/smoke_http.py https://<service>.onrender.com
   ```

A real Render deployment cannot be created from this repository without Render
credentials. The committed Blueprint and the local Docker/HTTP checks prove the
same image and transport path; the steps above are the only remaining manual
action.

## Free-tier behavior

Render's free web tier runs 0.1 CPU / 512 MB. A free service spins down after
**15 minutes without inbound traffic** and spins back up on the next request.
Spin-up takes **about one minute**; Render shows a loading page to browsers
during that time. An MCP client may time out or fail on the first request after
idle, so retry once after roughly a minute. This is acceptable for a demo
(PRD, Free-tier hosting caveat) and is why `/health` is cheap and does not call
PSX.

## Health and readiness

`GET /health` and `GET /ready` return the same JSON:

```json
{
  "status": "ok",
  "ready": true,
  "name": "psx-mcp",
  "version": "1.0.0",
  "transport": "http"
}
```

They answer from process state only. There is no upstream PSX check: readiness
means this process can serve MCP. A PSX outage must not make the host kill an
otherwise healthy server, and the endpoint must stay fast enough for a free-tier
cold start and Render's health check.

## Security and data caveats

- **No authentication.** The hosted endpoint is public, like the PRD's public
  status and agent views. Anyone can call the tools. Deploy it as a public demo,
  keep the source-policy rate limits in place, and do not treat it as a
  production market-data service. Add auth or a gateway before exposing it more
  widely.
- **Rate limits.** Calls reach PSX through the existing polite client (robots,
  retries, backoff, one shared client per process). A public endpoint can be
  abused to multiply upstream traffic; the free instance is not sized for that.
- **Attribution and disclaimer.** Every successful tool response carries
  `meta.disclaimer` ("Not investment advice. Data may be delayed...") plus
  source and freshness metadata. Clients should surface it.

> Data sourced from the Pakistan Stock Exchange (PSX) and the PSX Data Portal.
> Delayed approximately 5 minutes. Not affiliated with, endorsed by, or licensed
> by PSX. Not investment advice.

See [`source-policy.md`](source-policy.md) for the accepted-risk decision,
attribution requirements, and rate limits. The release checklist and the
external Render/Vercel credential gate are recorded in
[`release.md`](release.md); this repository does not perform a hosted
deployment. The end-to-end module and data-flow view is in
[`architecture.md`](architecture.md).
