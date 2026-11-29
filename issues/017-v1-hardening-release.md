## Parent PRD

`issues/prd.md`

## What to build

Harden and release v1.0. Close the remaining KSE-100 coverage gaps, verify cache/backoff behavior under repeated and concurrent requests, finalize the README with local and hosted install paths, document architecture and known limitations, and publish the v1.0 milestone (PRD Milestone scoping; User stories 53–55; Success metrics).

## Acceptance criteria

- [ ] The live coverage report shows full KSE-100 quote coverage, or documents the remaining exceptions.
- [ ] Cache and backoff behavior is verified under repeated and concurrent requests.
- [ ] The README covers `uvx`, the hosted connector, Docker, the dashboard, and all harness commands.
- [ ] Architecture, source limitations, and ToS/quota decisions are documented.
- [ ] The v0.1–v1.0 milestone roadmap is recorded with delivered scope.
- [ ] The release checklist passes: unit, live, eval, Playwright, packaging, and deploy smoke tests.
- [ ] A v1.0 tag/release is published.

## Blocked by

- Blocked by `issues/009-live-scheduled-suite.md`
- Blocked by `issues/011-tool-use-eval-harness.md`
- Blocked by `issues/016-playwright-e2e-ci.md`

## User stories addressed

- User story 53
- User story 54
- User story 55
