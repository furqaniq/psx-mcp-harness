## Parent PRD

`issues/prd.md`

## What to build

Add the live, scheduled reliability suite. Mark live tests with `@pytest.mark.live` and exclude them from the default run. Cover KSE-100 quote coverage as a pass percentage, cross-source price drift beyond tolerance, financials spot-checks for large caps, and a plausible day-over-day sector index range. Add a second source client for cross-checking. Run the suite from a scheduled GitHub Actions workflow that writes results JSON and surfaces source breakage (PRD 8.1; Test Case Catalog 16.2; User stories 31–32).

## Acceptance criteria

- [ ] `pytest -m live` runs against real sources; the default `pytest` run excludes live tests.
- [ ] KSE-100 quote coverage reports a pass count and percentage.
- [ ] A cross-source drift test flags differences beyond a documented tolerance.
- [ ] Financials spot-check and sector-index sanity tests exist and report per-case detail.
- [ ] A scheduled GitHub Actions workflow runs the live suite and writes results JSON.
- [ ] Failures identify the source and case, so markup changes are visible in CI.
- [ ] The live job is separate from the unit job, so scraper failures fail independently.

## Blocked by

- Blocked by `issues/003-polite-data-access-cache.md`
- Blocked by `issues/008-reliability-harness-results-json.md`
- Blocked by `issues/010-source-tos-quota-gate.md`

## User stories addressed

- User story 28
- User story 29
- User story 31
- User story 32
- User story 34
- User story 35
