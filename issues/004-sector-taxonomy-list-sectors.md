## Parent PRD

`issues/prd.md`

## What to build

Add the canonical PSX sector taxonomy and `list_sectors()` end-to-end. Commit a versioned sector fixture, load it through the symbol/taxonomy module, and return the canonical names with the standard timestamp/source/disclaimer envelope. This taxonomy becomes the shared source of truth for `get_sector_performance` and sector tests (PRD Schema decisions — Sector taxonomy; Tool signatures).

## Acceptance criteria

- [ ] A versioned sector taxonomy fixture is committed.
- [ ] `list_sectors()` returns the canonical sector names, deterministically sorted, with envelope metadata.
- [ ] A test asserts the tool output matches the fixture exactly.
- [ ] The same taxonomy is reusable by `get_sector_performance` and its tests.
- [ ] The tool requires no network access.

## Blocked by

- Blocked by `issues/001-bootstrap-get-quote.md`

## User stories addressed

- User story 11
