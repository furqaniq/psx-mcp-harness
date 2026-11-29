## Parent PRD

`issues/prd.md`

## What to build

Ship `get_sector_performance(sector)` end-to-end. Use the PSX Data Portal sector client and a Pydantic sector model to return the sector index value, change, % change, top gainers/losers (symbol plus move), aggregate up/down counts, data timestamp, source, and disclaimer. Unknown sectors return a typed error that names valid sectors. Add fixture-backed schema and sanity tests (PRD 7.3; Test Case Catalog 16.1).

## Acceptance criteria

- [ ] `get_sector_performance(sector)` returns index value/change/% change, top gainers/losers, aggregate stats, timestamp, source, and disclaimer.
- [ ] An unknown sector returns a typed error (ideally listing valid sectors) rather than an empty or guessed result.
- [ ] Gainers/losers are ordered and their moves are internally consistent.
- [ ] Fixture-backed tests cover schema, plausible index bounds, and the unknown-sector path.
- [ ] The source client remains isolated; raw payload shapes do not leak into the response.

## Blocked by

- Blocked by `issues/004-sector-taxonomy-list-sectors.md`

## User stories addressed

- User story 9
- User story 10
- User story 23
- User story 25
