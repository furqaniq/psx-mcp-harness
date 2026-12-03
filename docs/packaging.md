# Packaging and release

This project builds a standard wheel and source distribution with `uv_build`
and ships three console scripts:

| Script | Entry point | Purpose |
|---|---|---|
| `psx-mcp` | `psx_mcp.server:main` | stdio MCP server (alias) |
| `psx-mcp-harness` | `psx_mcp.server:main` | stdio MCP server (matches the distribution name) |
| `psx-eval` | `psx_mcp.evals.cli:main` | Gemini tool-use eval (requires the `eval` extra) |

The distribution is `psx-mcp-harness`, the import package is `psx_mcp`, and the
version comes from package metadata. `psx_mcp.__version__` reads
`importlib.metadata.version(...)`, and `create_server()` passes that value to
FastMCP, so the MCP `serverInfo` matches the installed distribution.

> **Do not install `psx-mcp` from PyPI.** That name is already used by an
> unrelated project. `psx-mcp-harness` is this project's distribution name;
> `psx-mcp` is only a console-script alias here.

## Build and inspect locally

```bash
uv sync
uv build
uv run python scripts/verify_dist.py dist
```

`verify_dist.py` reads the name, version, and entry points from
`pyproject.toml` and checks that:

- the wheel contains the server package, all three data JSON files, and
  `psx_mcp/data/prompts.yaml`;
- `entry_points.txt` contains all three console scripts, including both
  `psx-mcp` and `psx-mcp-harness` server entry points;
- runtime metadata keeps `fastmcp`, `httpx`, `pydantic`, `beautifulsoup4`, and
  `pdfplumber`, and excludes pytest, ruff, mypy, typing stubs, `google-genai`,
  and `pyyaml`;
- `Provides-Extra: eval` exists and carries `google-genai` and `pyyaml`;
- the sdist contains `pyproject.toml` and the package source tree.

It prints a summary and exits non-zero with a problem list on failure. It does
not install either artifact.

## Install the wheel and smoke-test stdio

Use a clean environment so the test proves the wheel is self-contained:

```bash
uv venv /tmp/psx-smoke
uv pip install --python /tmp/psx-smoke/bin/python dist/*.whl
uv run python scripts/smoke_stdio.py /tmp/psx-smoke/bin/psx-mcp
```

The smoke test launches the installed console script over MCP stdio, lists the
five tools, checks `serverInfo.name` and `serverInfo.version`, then calls the two
offline tools: `list_sectors` (packaged taxonomy) and `search_symbol("OGDC")`
(packaged KSE-100 snapshot). It never calls a network tool.

The optional eval harness needs its extra:

```bash
uv pip install --python /tmp/psx-smoke/bin/python "dist/psx_mcp_harness-1.0.0-py3-none-any.whl[eval]"
```

The `eval` extra is required because `google-genai` and `pyyaml` are not runtime
dependencies of the server. The plain wheel is enough for `psx-mcp` or
`psx-mcp-harness`.

## Run with `uvx`

Once the project is published:

```bash
uvx psx-mcp-harness
uvx psx-mcp-harness==1.0.0
```

`uvx` runs the console script whose name matches the distribution, so this
launches the server. The `psx-mcp` script is an alias for the same server:

```bash
uvx --from psx-mcp-harness psx-mcp
```

Do not run `uvx psx-mcp` without `--from psx-mcp-harness`: that name belongs to
a different PyPI project.

A local wheel works without PyPI:

```bash
uvx --from ./dist/<wheel> psx-mcp
```

Sample MCP client configuration for a published package:

```json
{
  "mcpServers": {
    "psx": {
      "command": "uvx",
      "args": ["psx-mcp-harness"]
    }
  }
}
```

Sample configuration for a local wheel:

```json
{
  "mcpServers": {
    "psx": {
      "command": "uvx",
      "args": ["--from", "/absolute/path/to/dist/<wheel>", "psx-mcp"]
    }
  }
}
```

## Release process

1. Update `project.version` in `pyproject.toml`. Keep it PEP 440 compatible.
2. Run `uv lock` if dependency metadata changed, then `uv sync --frozen`.
3. Run the verification commands above and the full offline suite.
4. Commit the version bump and the regenerated `uv.lock`.
5. Tag the commit `vX.Y.Z`, matching `project.version` exactly (for example
   version `1.0.0` gets tag `v1.0.0`).
6. Push the tag. `.github/workflows/publish.yml` builds and validates the
   artifacts, and publishes them with PyPI trusted publishing.

The full v1.0 checklist, including the clean-venv smoke test and the external
PyPI blocker, is in [`release.md`](release.md). As of 2026-12-03 the PyPI
JSON API for `psx-mcp-harness` returns 404 and no trusted publisher/environment
exists, so a `v1.0.0` tag would currently fail at the publish step. Do not tag
until the release owner has created the project and configured the
`pypi` environment.

The workflow also has a manual `workflow_dispatch` path with a boolean
`publish` input. Dispatching with `publish` unset or false only builds and
verifies. It never publishes on a pull request. If the tag does not match the
installed package version, the build job fails before producing artifacts.

## PyPI trusted publishing

Publishing uses OpenID Connect, so no API token or password is stored in
GitHub. Configure a trusted publisher on PyPI with:

| Field | Value |
|---|---|
| Owner | `furqaniq` |
| Repository | `psx-mcp-harness` |
| Workflow filename | `publish.yml` |
| Environment | `pypi` |

The publish job declares `environment: pypi` and `id-token: write`, and uses
`pypa/gh-action-pypi-publish@release/v1` without a token secret.

## Dependencies

| Layer | Packages |
|---|---|
| Runtime (`project.dependencies`) | `beautifulsoup4`, `fastmcp`, `httpx`, `pdfplumber`, `pydantic` |
| Eval extra (`[project.optional-dependencies] eval`) | `google-genai`, `pyyaml` |
| Dev group (`[dependency-groups] dev`) | Eval extra plus pytest, pytest-asyncio, respx, ruff, mypy, and typing stubs |

`uv sync` installs the dev group for local work and CI. The built wheel does not
require the dev group; only an installed `psx-eval` needs
`psx-mcp-harness[eval]`.

The packaged prompt catalogue lives at `src/psx_mcp/data/prompts.yaml` and is a
byte-identical copy of `evals/prompts.yaml`. An offline test compares the two so
the eval's ground truth cannot drift. At runtime, `psx-eval` resolves prompts in
this order:

1. `PSX_EVAL_PROMPTS`, when set;
2. the repository checkout's `evals/prompts.yaml`, when present;
3. the installed package's `psx_mcp/data/prompts.yaml`.
