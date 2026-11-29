## Parent PRD

`issues/prd.md`

## What to build

Build the canonical symbol index and `search_symbol(query)` end-to-end. Commit a versioned KSE-100 ticker/company-name fixture and a symbol resolution module that is the single source of truth for valid symbols. Implement exact-ticker ranking above prefix and fuzzy company-name matches, deterministic tie-breaking, and an empty/typed result for unknown input rather than a guessed ticker. Wire the tool into the MCP server and cover it with offline fixture tests (PRD Implementation Decisions — Symbol resolution module; Search contract).

## Acceptance criteria

- [ ] A canonical ticker/company/sector fixture is committed and loaded by the resolution module.
- [ ] An exact ticker query (e.g. `OGDC`) returns itself as the top match.
- [ ] Fuzzy/partial company names (e.g. `meezan bank`, `Oil and Gas Development`) resolve to the correct ticker.
- [ ] Unknown input returns an empty/typed result, never a fabricated match.
- [ ] Ranking is exact > prefix > fuzzy and deterministic for ties.
- [ ] Fixture tests cover exact, fuzzy, typo, and unknown cases with no network access.

## Blocked by

- Blocked by `issues/001-bootstrap-get-quote.md`

## User stories addressed

- User story 5
- User story 6
- User story 20
- User story 30
- User story 33
