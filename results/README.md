# Results histories

There are two committed histories, both using the same versioned schema:

| File | Harness | Produced by |
|---|---|---|
| `results/reliability/history.json` | `reliability` | Fixture-backed reliability suite (`pytest -m reliability`) |
| `results/live/history.json` | `live` | Live scheduled suite (`pytest -m live`) |

The dashboard reads these files; there is no database. Playwright assertions use
the same shape, so it is a contract. Keeping live and fixture results in
separate files means a scraper outage cannot lower the fixture pass rate.

## Shape

The file is a versioned envelope with runs appended newest-last:

```json
{
  "schema_version": 1,
  "harness": "reliability",
  "updated_at": "2026-11-30T17:00:05Z",
  "runs": [
    {
      "schema_version": 1,
      "harness": "reliability",
      "run_id": "run-20261130T170000Z-abc123",
      "started_at": "2026-11-30T17:00:00Z",
      "finished_at": "2026-11-30T17:00:05Z",
      "duration_ms": 5000,
      "mode": "fixture",
      "environment": {
        "python": "3.12.8",
        "platform": "linux-x86_64",
        "package_version": "0.1.0",
        "git_sha": "684bce1",
        "git_dirty": false,
        "ci": true
      },
      "summary": {
        "total": 17,
        "passed": 17,
        "failed": 0,
        "skipped": 0,
        "pass_rate": 1.0
      },
      "cases": [
        {
          "id": "quote.schema",
          "tool": "get_quote",
          "description": "Quote payload matches the domain schema",
          "status": "passed",
          "duration_ms": 4,
          "error": null
        }
      ]
    }
  ]
}
```

## Field semantics

| Field | Meaning |
|---|---|
| `schema_version` | Results schema version; currently `1`. |
| `harness` | `reliability` for the fixture file, `live` for the live file. |
| `updated_at` | `finished_at` of the newest run (`runs[-1]`). |
| `run_id` | UTC timestamp plus a six-hex-digit random suffix; unique per run. |
| `mode` | `fixture` for the reliability file, `live` for the live file. |
| `environment.python` | Interpreter version that ran the suite. |
| `environment.platform` | `sys.platform` and machine, e.g. `linux-x86_64`. |
| `environment.package_version` | Installed `psx-mcp` version, or `null` if unavailable. |
| `environment.git_sha` / `git_dirty` | Short HEAD and dirty flag; both `null` if git is unavailable. |
| `environment.ci` | Whether `CI` is set in the environment. |
| `summary.total` | Number of cases that ran. |
| `summary.passed` / `failed` / `skipped` | Case counts. |
| `summary.pass_rate` | `passed / (passed + failed)`, or `null` when the denominator is zero. Skipped cases are excluded. |
| `cases[].status` | `passed`, `failed`, or `skipped`. Any failed phase makes a case failed. |
| `cases[].duration_ms` | Summed setup, call, and teardown time. |
| `cases[].error` | First failure as `{type, message, where}`; message is truncated to 4000 characters. |

The latest run is always `runs[-1]`. The history keeps at most **50 runs**;
appending a 51st drops the oldest run.

## Regenerating locally

```bash
uv run pytest -m reliability --reliability-results results/reliability/history.json
```

`PSX_RELIABILITY_RESULTS` is an equivalent fallback for environments where a
conftest-declared CLI option is not available during early argument parsing;
CI uses it:

```bash
PSX_RELIABILITY_RESULTS=results/reliability/history.json uv run pytest -m reliability
```

The CLI option wins when both are set. The write is atomic (temporary file plus
replace) and appends to existing history. A malformed existing file fails
loudly instead of being overwritten. Plain `uv run pytest` never writes this
file.

## Live history

The live suite writes the same schema with `"harness": "live"` and
`"mode": "live"`:

```bash
uv run pytest -m live --live-results results/live/history.json
```

`PSX_LIVE_RESULTS` is the CI fallback:

```bash
PSX_LIVE_RESULTS=results/live/history.json uv run pytest -m live
```

Live cases are named by tool, case id, and description, and failures include
the symbol or sector plus a short error. The history never contains raw pages or
filings: only pass/fail, timings, and derived values such as price differences.

## CI behavior

`.github/workflows/unit.yml` runs the full offline suite on every push and pull
request. On pushes to `main` it then runs the reliability suite and commits the
updated history with `[skip ci]`; failures are recorded because the results
step runs with `if: always()`, and the workflow still fails when either pytest
run fails. Pull requests never commit results.

`.github/workflows/live.yml` runs the live suite on weekdays after the PSX
session and on manual dispatch. It never runs on pull requests, has a 45-minute
timeout, and commits `results/live/history.json` on `main` with `[skip ci]`. A
live failure fails only that workflow, so scraper breakage is visible without
blocking unit CI.

The reliability suite is fixture-backed: `tests/conftest.py` blocks real socket
connections for every test not marked `live`, so a regression that adds an
unexpected network call fails the suite rather than silently depending on PSX.
