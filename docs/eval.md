# Tool-use eval harness

Status: implemented (issue 011). This harness measures whether a model chooses
the right PSX MCP tool and passes the right arguments. It is separate from the
fixture reliability suite (scraper correctness) and the live suite (real-source
coverage), so a model-selection regression fails independently.

The harness is not a pytest live suite. It is a small CLI:

```bash
uv run psx-eval --results results/eval/history.json
```

## What it measures

The catalogue in `evals/prompts.yaml` is ground truth: ten natural-language
prompts, each with one expected tool and the arguments that tool should receive.
The model is forced to call a function, so the run measures tool selection rather
than general trivia. The server's real tool names, descriptions, and JSON
schemas are read through an in-memory FastMCP client; no PSX request is made and
no data tool is called.

| Prompt id | Expected tool | What it checks |
|---|---|---|
| `quote.ogdc` | `get_quote` | Explicit ticker |
| `quote.hbl` | `get_quote` | Explicit ticker |
| `quote.mcb` | `get_quote` | Explicit ticker |
| `search.company_name` | `search_symbol` | Company-name search (`Meezan Bank`) |
| `search.partial_ticker` | `search_symbol` | Partial-ticker search (`HB`) |
| `sector.fertilizer_canonical` | `get_sector_performance` | Canonical sector name |
| `sector.food_alias` | `get_sector_performance` | Alias/case variant with `&`/`AND` |
| `sectors.list` | `list_sectors` | Empty-argument tool |
| `financials.ogdc` | `get_company_financials` | Explicit ticker |
| `financials.luck` | `get_company_financials` | Explicit ticker |

All five tools are covered. Each entry also has a human-readable `description`
and may set `allow_extra_args` when a model is legitimately allowed to add an
extra argument; otherwise extra arguments fail the prompt.

## How a run works

1. `evals/prompts.yaml` is loaded and validated into Pydantic models. Duplicate
   ids, unknown tools, blank fields, and malformed YAML fail before any call.
2. An in-memory `fastmcp.Client(create_server())` lists the server's actual
   tools and JSON schemas. The eval never calls a data tool, so it cannot touch
   live PSX or the committed fixtures.
3. Ground truth is validated against those schemas: every expected tool and
   argument must exist, and every required schema argument must be present.
4. Each prompt is sent to Gemini with the real schemas in one request. The call
   is forced with
   `types.ToolConfig(function_calling_config=types.FunctionCallingConfig(mode="ANY"))`,
   `temperature=0`, and an HTTP retry policy of `attempts=1` (no automatic
   retries). Gemini 3.x models are called on the `v1beta` API; the SDK's `v1`
   default returned `504` for this model. A request timeout
   (`PSX_GEMINI_TIMEOUT_MS`, default `45000`) prevents an unattended run from
   hanging indefinitely. Gemini 3.1 additionally gets `thinking_budget=0`; 3.5
   rejects that value and runs with its default. Requests are spaced by
   `PSX_GEMINI_MIN_INTERVAL_SECONDS` (default `12`) so ten sequential calls stay
   under a low free-tier requests-per-minute cap; the request budget still caps
   the run at ten calls.
5. The returned call(s) are scored against ground truth; the best matching call
   is used when the model returns more than one.
6. A versioned run record is appended to `results/eval/history.json`.

The default model is `gemini-3.5-flash-lite`. Override it with
`PSX_GEMINI_MODEL` or `--model`; `gemini-3.1-flash-lite` remains selectable
when that model is not experiencing high demand. `GEMINI_API_KEY` is read from
the environment only; it is never printed. If the key is absent, the CLI exits
with code 2 and a clear error before making any model call.

## Scoring categories

A prompt passes only when the tool name and every expected argument match and no
unexpected argument is present. Failures are reported separately:

| Kind | Meaning |
|---|---|
| `wrong_tool` | The model called a different tool. |
| `missing_arg` | An expected argument was absent. |
| `mismatched_value` | An argument was present but had the wrong value. |
| `unexpected_arg` | An argument the prompt did not allow was present. |
| `model_error` | The API failed or returned no tool call. |

A single prompt can report `wrong_tool`, `missing_arg`, and `mismatched_value`
at the same time; the categories are never collapsed into one.

Normalization rules:

- String arguments ignore case and collapse runs of whitespace.
- Sector arguments also treat `&` and `AND` as equivalent, matching the
  server's own sector folding. Other strings keep their punctuation.
- Numeric arguments compare exactly; `5` and `5.0` are equal, but
  `5.0000001` and `"5"` are not.
- `list_sectors` expects `{}`; any argument fails unless the prompt entry lists
  it in `allow_extra_args`.

## Results JSON

One file, `results/eval/history.json`, is appended newest-last and capped at 50
runs. Writes are atomic (temporary file plus replace), and a malformed existing
file fails loudly instead of being overwritten. The default path can be
overridden with `--results` or `PSX_EVAL_RESULTS`; the CLI option wins.

The history envelope is schema v1 with `"harness": "eval"`. Each run carries
`model`, the configured `request_budget`, the captured environment, an aggregate
summary, and per-prompt detail:

```json
{
  "schema_version": 1,
  "harness": "eval",
  "run_id": "run-20261202T174556Z-ec0d2f",
  "started_at": "2026-12-02T17:45:56.003400Z",
  "finished_at": "2026-12-02T17:45:56.129256Z",
  "duration_ms": 126,
  "model": "gemini-3.5-flash-lite",
  "request_budget": 10,
  "environment": {
    "python": "3.14.4",
    "platform": "linux-x86_64",
    "package_version": "0.1.0",
    "git_sha": "1e4301b",
    "git_dirty": false,
    "ci": true
  },
  "summary": {
    "total": 10,
    "passed": 7,
    "failed": 3,
    "pass_rate": 0.7,
    "failure_kinds": {
      "wrong_tool": 1,
      "missing_arg": 1,
      "mismatched_value": 1,
      "unexpected_arg": 0,
      "model_error": 0
    }
  },
  "prompts": [
    {
      "id": "quote.ogdc",
      "tool": "get_quote",
      "prompt": "What is the latest share price of OGDC?",
      "expected_tool": "get_quote",
      "actual_tool": "get_company_financials",
      "expected_args": {"symbol": "OGDC"},
      "actual_args": {"symbol": "OGDC"},
      "status": "failed",
      "failure_kinds": ["wrong_tool"],
      "messages": ["Expected tool 'get_quote', model called 'get_company_financials'."],
      "duration_ms": 41
    }
  ]
}
```

The summary's `failure_kinds` map always contains all five keys, including zero
counts, so the shape is stable for the dashboard. `prompts[].tool` is the
expected tool (the same field name the reliability history uses);
`expected_tool` and `actual_tool` make the comparison explicit. A missing file
is a supported empty state.

## Quota guard and source policy

The signed-off decision in [`docs/source-policy.md`](source-policy.md) allows an
unattended, fixture-backed eval with a hard cap of 10 requests per run and one
run per day.

- `PSX_GEMINI_MAX_REQUESTS_PER_RUN` defaults to `10`.
- The runner refuses to start when the prompt count exceeds the cap.
- Every model request is counted; crossing the cap raises instead of making
  another call.
- There are no automatic retries, and each prompt is exactly one request.
- The eval only sends the prompt text and the server's public tool schemas to
  Gemini. It never calls a data tool, so no PSX quote, financial, or sector
  payload is sent to the model provider.

**Before enabling the scheduled workflow**, the maintainer must open
`https://aistudio.google.com/rate-limit` for the project, read the actual
free-tier RPM/RPD limits, and lower the cap if necessary to the smaller of 10
requests or 10% of the daily limit. The project-level limits are not published
anonymously, so they cannot be asserted in this repository. Record the observed
limits and check date alongside the enablement change.

## Running locally

```bash
uv sync
export GEMINI_API_KEY="..."   # never commit this
uv run psx-eval --results results/eval/history.json
```

From an installed package (the eval extra supplies `google-genai` and `pyyaml`):

```bash
uvx --from 'psx-mcp-harness[eval]' psx-eval
# or, for a local wheel:
uvx --from '/absolute/path/to/psx_mcp_harness-0.1.0-py3-none-any.whl[eval]' psx-eval
```

The installed wheel ships a byte-identical copy of `evals/prompts.yaml` at
`psx_mcp/data/prompts.yaml`, so `psx-eval` does not need a repository checkout.
The distribution is `psx-mcp-harness`; do not install the unrelated `psx-mcp`
project from PyPI. See [packaging.md](packaging.md).

Useful options:

```bash
uv run psx-eval --help
uv run psx-eval --prompts evals/prompts.yaml --model gemini-3.5-flash-lite
PSX_EVAL_RESULTS=results/eval/history.json uv run psx-eval
uv run psx-eval --min-pass-rate 0.9 --results results/eval/history.json
```

Environment variables:

| Variable | Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | required | API key; never printed or committed |
| `PSX_GEMINI_MODEL` | `gemini-3.5-flash-lite` | Model override (`gemini-3.1-flash-lite` also works when available) |
| `PSX_GEMINI_TIMEOUT_MS` | `45000` | Per-request timeout in milliseconds |
| `PSX_GEMINI_MIN_INTERVAL_SECONDS` | `12` | Minimum spacing between sequential calls |
| `PSX_GEMINI_MAX_REQUESTS_PER_RUN` | `10` | Hard per-run request cap |
| `PSX_EVAL_RESULTS` | `results/eval/history.json` | Results history path |
| `PSX_EVAL_PROMPTS` | repo `evals/prompts.yaml`, else packaged copy | Prompt catalogue path |

Exit codes:

| Code | Meaning |
|---|---|
| `0` | The run was written and the pass rate met `--min-pass-rate` (default `1.0`). |
| `1` | The run was written but the pass rate was below the minimum. |
| `2` | Configuration problem (missing key, bad prompts, bad budget, or bad history). No model call is made for a missing key. |

CI uses `--min-pass-rate 0.9`. The first real run measured **9/10 (90%)**: the
`quote.mcb` prompt still resolves to `search_symbol` instead of `get_quote`, and
that failure stays visible in the history. A run at or above 90% passes the job;
a regression below 90% fails it. The threshold is a regression gate, not a claim
that the failed prompt is correct.

The offline suite never needs a key:

```bash
uv run pytest tests/test_eval_scoring.py tests/test_eval_prompts.py \
  tests/test_eval_runner.py tests/test_eval_results.py
```

Those tests use a deterministic fake caller and the real in-memory tool list.
`tests/conftest.py` blocks real sockets for every non-live test, so a regression
that adds an unexpected network call fails instead of reaching Gemini.

## CI behavior

`.github/workflows/eval.yml` runs on a daily schedule (`0 11 * * *`, one run per
day) and on manual dispatch. It never runs on pull requests. It uses
`permissions: contents: write`, installs uv 0.13.10, runs `uv sync --frozen`,
and invokes:

```bash
uv run psx-eval --results results/eval/history.json
```

with `PSX_GEMINI_MAX_REQUESTS_PER_RUN=10`.

Secrets cannot be referenced directly in an `if:` expression, so the workflow
gates in the shell with `[ -z "${GEMINI_API_KEY:-}" ]`:

- If the secret is absent, the step prints a notice, writes `ran=false`, and
  exits successfully. The workflow does not fake a pass and does not fail merely
  because the key is not configured.
- If the secret is present and the eval ran, the workflow commits
  `results/eval/history.json` on `main` with `[skip ci]`, using the same bounded
  pull/rebase/push retry as the live workflow. A failing eval still writes and
  commits its history, so the failure is visible over time; the eval step itself
  exits non-zero so the job fails.

Real-model verification therefore requires the maintainer to:

1. Read the project's AI Studio RPM/RPD limits and adjust the cap if needed.
2. Add `GEMINI_API_KEY` as a repository secret.
3. Dispatch the workflow once and confirm the committed history contains a real
   run (not an empty or fabricated one).

Until those steps happen, the offline tests verify the harness wiring, scoring,
budget guard, results writer, and CLI, but they do **not** verify that a live
Gemini call succeeds.
