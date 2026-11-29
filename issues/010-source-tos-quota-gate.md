## Parent PRD

`issues/prd.md`

## What to build

Run the human-in-the-loop gate for scraping legality and free-tier quotas. Review each source's terms and `robots.txt`, document permitted usage, attribution, and rate expectations, and record the decision. Verify the current Gemini free-tier daily/per-minute limits at ai.google.dev and document them with a date. Produce a go/no-go recommendation for production reliance and unattended live/eval schedules (PRD Open gate — ToS/legal; Open question — Gemini limits; Risks).

## Acceptance criteria

- [ ] Each source (PSX Data Portal, PSX main site, third-party aggregators) has a documented ToS/`robots.txt` decision.
- [ ] Permitted usage, attribution, and rate limits are recorded in a docs page.
- [ ] Gemini free-tier limits are verified at ai.google.dev and documented with the verification date.
- [ ] A go/no-go recommendation for the live suite and unattended eval scheduling is recorded.
- [ ] Any source that is not permitted is removed from the default source list.
- [ ] The maintainer reviews and signs off on the decisions.

## Blocked by

None - can start immediately.

## User stories addressed

- User story 19
- User story 42
