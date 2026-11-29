## Parent PRD

`issues/prd.md`

## What to build

Ship `get_company_financials(symbol)` for a core set of large-cap companies using a structured HTML/JSON source first. Define a Pydantic financials model covering EPS TTM and latest quarter, P/E, dividend yield/last dividend, market cap, book value per share, sector, and source reference. Missing or ambiguous figures are represented as typed nulls with an explanation — never guessed. Add fixture-backed schema and P/E-plausibility tests (PRD 7.2; Test Case Catalog 16.1).

## Acceptance criteria

- [ ] `get_company_financials(symbol)` returns EPS TTM, EPS latest quarter, P/E, dividend yield/last dividend, market cap, book value/share, sector, source, timestamp, and disclaimer.
- [ ] Missing or ambiguous figures are typed nulls with an explanation, never fabricated values.
- [ ] An unknown symbol returns a typed error.
- [ ] Fixture-backed tests cover the full schema, P/E plausibility (null or 0–500), and missing-field behavior.
- [ ] The source client is modular and replaceable per source.

## Blocked by

- Blocked by `issues/001-bootstrap-get-quote.md`
- Blocked by `issues/002-symbol-resolution-search.md`

## User stories addressed

- User story 7
- User story 8
- User story 12
- User story 24
