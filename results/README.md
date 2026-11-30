# Reliability results

`results/reliability/history.json` is the committed reliability history. The
dashboard reads only this file; there is no database. Playwright assertions use
the same file, so its shape is a contract.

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
| `harness` | Always `reliability` for this file. |
| `updated_at` | `finished_at` of the newest run (`runs[-1]`). |
| `run_id` | UTC timestamp plus a six-hex-digit random suffix; unique per run. |
| `mode` | `live` only when pytest's `-m` expression selects live tests without excluding them; otherwise `fixture`. |
| `environment.python` | Interpreter version that ran the suite. |
| `environment.platform` | `sys.platform` and machine, e.g. `linux-x86_64`. |
| `environment.package_version` | Installed `psx-mcp` version, or `null` if unavailable. |
| `environment.git_sha` / `git_dirty` | Short HEAD and dirty flag; both `null` if git is unavailable. |
| `environment.ci` | Whether `CI` is set in the environment. |
| `summary.total` | Number of reliability cases that ran. |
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

## CI behavior

`.github/workflows/unit.yml` runs the full offline suite on every push and pull
request. On pushes to `main` it then runs the reliability suite and commits the
updated history with `[skip ci]`; failures are recorded because the results
step runs with `if: always()`, and the workflow still fails when either pytest
run fails. Pull requests never commit results.

The reliability suite is fixture-backed: `tests/conftest.py` blocks real socket
connections for every test not marked `live`, so a regression that adds an
unexpected network call fails the suite rather than silently depending on PSX.
