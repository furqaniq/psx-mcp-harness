## Parent PRD

`issues/prd.md`

## What to build

Add PDF financial-statement parsing and harden the financials path. Use `pdfplumber` to extract figures from committed PSX filing fixtures, normalize them into the existing financials model, merge/fall back with the structured source, and return typed parse errors when a filing is inconsistent. Keep the parser isolated behind the source-client interface so a broken source can be fixed without touching unrelated code (PRD Data access layer — PDF parser; Highest-risk component; User story 56).

## Acceptance criteria

- [ ] The parser extracts EPS, P/E inputs, dividend, market cap, and book value from at least one real fixture filing.
- [ ] Parsed values are normalized into the existing financials model, with source attribution identifying the filing.
- [ ] Inconsistent or unparseable PDFs return a typed parse error, never partial fabricated values.
- [ ] Fixture PDFs are committed and parser tests run offline.
- [ ] The parser is isolated behind the source-client interface, so other sources are unaffected.
- [ ] Known limitations and fallback behavior are documented.

## Blocked by

- Blocked by `issues/006-company-financials.md`

## User stories addressed

- User story 7
- User story 8
- User story 12
- User story 24
- User story 56
