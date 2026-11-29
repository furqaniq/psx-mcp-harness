## Parent PRD

`issues/prd.md`

## What to build

Harden the data access layer with an in-memory TTL cache and polite HTTP behavior. Wrap source calls in `cachetools` with a short TTL for quotes (1–5 min) and a long TTL for financials/sector data (24h), serve stale values during brief outages, check `robots.txt`, and apply exponential backoff with jitter on 429/5xx. Make the behavior observable through `get_quote` and cover it with deterministic tests (PRD Implementation Decisions — Cache layer; Non-functional requirements; Data Sources).

## Acceptance criteria

- [ ] The cache layer wraps source calls with configurable TTLs (short for quotes, long for financials/sectors).
- [ ] Repeated quote requests within the TTL do not hit the network; expired entries refresh.
- [ ] On source outage, a stale cached value is served with an explicit stale marker; with no cache, a typed source-unavailable error is returned.
- [ ] The HTTP client checks `robots.txt` and applies exponential backoff with jitter on 429/5xx.
- [ ] Tests cover cache hit/miss/expiry, stale-serve, backoff, and robots-denied paths deterministically.
- [ ] Identical concurrent requests are coalesced or served from cache rather than hammering the source.

## Blocked by

- Blocked by `issues/001-bootstrap-get-quote.md`

## User stories addressed

- User story 18
- User story 19
- User story 57
- User story 58
