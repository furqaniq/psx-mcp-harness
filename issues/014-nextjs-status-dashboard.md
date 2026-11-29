## Parent PRD

`issues/prd.md`

## What to build

Build the Next.js status dashboard that reads committed results JSON. Create the Next.js app, port the visual language from the existing `ui/` mockups, render the latest reliability and eval results, last N runs, success-% trend, and per-case detail, and handle missing or malformed results with a supported empty state. No database (PRD 9; Dashboard data contract; User stories 43–44, 46).

## Acceptance criteria

- [ ] A Next.js app builds and serves a status page.
- [ ] The page reads committed results JSON (no database) and shows latest reliability and eval pass/fail counts.
- [ ] Last N runs and success-% trend are visible for both harnesses.
- [ ] Missing or malformed results render a supported empty state instead of crashing.
- [ ] The existing `ui/` mockups are used as the visual reference.
- [ ] The status page makes no secret-bearing calls.

## Blocked by

- Blocked by `issues/008-reliability-harness-results-json.md`

## User stories addressed

- User story 43
- User story 44
- User story 46
