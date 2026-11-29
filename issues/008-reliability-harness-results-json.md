## Parent PRD

`issues/prd.md`

## What to build

Build the reliability harness foundation: shared validators for schema, sanity bounds, cross-field consistency, and symbol coverage; a fixture-backed pytest suite exercising every implemented tool; a stable results JSON schema and writer with per-run metadata and per-case detail; and a GitHub Actions unit job on every push. This consolidates the per-tool tests from earlier slices into a reportable harness (PRD 8.1; Test Case Catalog 16.1; Schema decisions — Results JSON).

## Acceptance criteria

- [ ] Shared validator modules cover schema, sanity, consistency, and coverage.
- [ ] The fixture-backed pytest suite exercises every implemented tool and runs offline in seconds.
- [ ] Results JSON includes run timestamp, mode, environment, per-case pass/fail, and aggregate pass rate.
- [ ] The results file is written to a committed path consumed by the dashboard.
- [ ] A GitHub Actions unit job runs on every push and fails when the harness fails.
- [ ] The default suite makes no live network calls.

## Blocked by

- Blocked by `issues/005-sector-performance.md`
- Blocked by `issues/006-company-financials.md`
- Blocked by `issues/007-pdf-financial-parser.md`

## User stories addressed

- User story 17
- User story 26
- User story 27
- User story 28
- User story 30
- User story 33
- User story 34
- User story 40
