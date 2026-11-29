## Parent PRD

`issues/prd.md`

## What to build

Build the Gemini tool-use eval harness. Add `evals/prompts.yaml` with the ten catalogued prompts and their expected tool/arguments, an in-memory MCP client that drives the server's real tool schemas, a `google-genai` wrapper with forced tool calling, a scorer that separates wrong-tool, missing-arg, and mismatched-value failures, and a results JSON writer. Run the eval in CI within the documented free-tier quota (PRD 8.2; Test Case Catalog 16.3; Eval contract).

## Acceptance criteria

- [ ] `evals/prompts.yaml` contains the ten catalogued prompts with expected tool and arguments.
- [ ] The eval drives a real Gemini model against the server's actual tool schemas via an in-memory MCP client (no transport).
- [ ] Tool calling is forced, so the run measures tool selection rather than general trivia.
- [ ] The scorer reports wrong tool, missing arg, and mismatched value separately.
- [ ] Results JSON contains per-prompt detail and an aggregate pass rate.
- [ ] The eval job runs in CI without exceeding documented free-tier quotas.
- [ ] Scoring logic has unit tests independent of the live LLM.

## Blocked by

- Blocked by `issues/002-symbol-resolution-search.md`
- Blocked by `issues/005-sector-performance.md`
- Blocked by `issues/006-company-financials.md`
- Blocked by `issues/008-reliability-harness-results-json.md`
- Blocked by `issues/010-source-tos-quota-gate.md`

## User stories addressed

- User story 36
- User story 37
- User story 38
- User story 39
- User story 40
- User story 41
- User story 42
