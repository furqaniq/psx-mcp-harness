# Live reliability suite

The live suite is the scheduled, real-source half of the reliability harness.
The fixture suite (`uv run pytest -m reliability`) proves the parsers against
recorded payloads on every push; the live suite proves the same surfaces still
exist and still agree with each other. It never runs on pull requests.

Run it with:

```bash
uv run pytest -m live
```

Record a run to the live history:

```bash
uv run pytest -m live --live-results results/live/history.json
```

`PSX_LIVE_RESULTS` is the environment-variable equivalent used by CI.

## What runs

| Case id | Tool | Source(s) | What it proves |
|---|---|---|---|
| `live.kse100_coverage` | `get_quote` | Data Portal company pages | Every committed KSE-100 symbol yields a parsed quote |
| `live.cross_source_drift` | `get_quote` | Data Portal company page vs PSX main-site market summary | The two PSX surfaces report the same last price within tolerance |
| `live.large_cap_financials` | `get_company_financials` | Data Portal company pages | Large-cap financials still parse into plausible EPS, P/E, and market cap |
| `live.sector_index_sanity` | `get_sector_performance` | Data Portal KSE-100 constituents table | The table has 100 rows and produces complete, plausible sector aggregates |

The session fixtures fetch each surface once, so the coverage and drift cases
share one pass over the company pages. A full run is about 107 requests:
100 company pages, one main-site market summary, five financial pages, and one
KSE-100 table. On 2026-12-02 the full run took **2 m 58 s**.

The second surface is the PSX main site's server-rendered
`https://www.psx.com.pk/market-summary/`. Each row carries a `data-srip`
attribute, so one request yields current prices for the whole board. It is used
only for this cross-check, never as a default quote source or bulk mirror.

## Tolerances

The thresholds are deliberate, documented, and overridable for investigation:

| Check | Default | Rationale |
|---|---|---|
| KSE-100 coverage | at least **95%** of attempted symbols | Allows a few delisted or temporarily broken pages without hiding a systemic break |
| Coverage universe | all **100** committed KSE-100 symbols | Full-coverage target; lower it only for local smoke runs |
| Cross-source drift | `max(Rs 0.50, 1% of the main-site price)` | Both surfaces are delayed snapshots taken seconds apart; this absorbs rounding and a short delay |
| Drift sample | **10** liquid symbols | Keeps the daily request count low while covering every major sector |
| P/E plausibility | **0–500** | Matches the fixture suite's sanity bound |
| KSE-100 row count | **100** | The index is defined with 100 constituents |
| KSE-100 weight sum | **100% ± 0.5** | The source rounds each weight to two decimals |
| Sector weighted change | **±15%** in one day | Far wider than a normal session, but catches a unit or scaling error |
| Sector contribution | **±5,000** index points | Catches a scaling error without pretending to know the exact index level |
| Sector index level | must be **null** | PSX publishes no per-sector index level; a value would be fabricated |

Every case reports per-symbol or per-sector detail on failure. The results
writer records the case id, tool, description, status, duration, and a
truncated error message — never a raw page or filing.

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `PSX_LIVE_COVERAGE_LIMIT` | 100 | Limit the coverage universe for a local smoke run |
| `PSX_LIVE_COVERAGE_MIN_PASS_PERCENT` | 95 | Minimum coverage pass percentage |
| `PSX_LIVE_DRIFT_SAMPLE` | 10 | Number of symbols in the drift comparison |
| `PSX_LIVE_DRIFT_ABSOLUTE` | 0.50 | Absolute price tolerance in PKR |
| `PSX_LIVE_DRIFT_RELATIVE` | 0.01 | Relative price tolerance |
| `PSX_LIVE_FINANCIALS_SYMBOLS` | `OGDC,LUCK,MCB,ENGRO,FFC` | Comma-separated large caps for the financials spot-check |
| `PSX_LIVE_SECTOR_MAX_CHANGE_PERCENT` | 15 | Maximum absolute sector weighted change |
| `PSX_LIVE_RESULTS` | unset | Results-JSON output path (CI sets `results/live/history.json`) |

A fast local smoke run:

```bash
PSX_LIVE_COVERAGE_LIMIT=3 \
PSX_LIVE_DRIFT_SAMPLE=3 \
PSX_LIVE_FINANCIALS_SYMBOLS=OGDC \
uv run pytest -m live
```

## Results and CI

Live results are written to `results/live/history.json`, a separate file from
the fixture reliability history. It uses the same schema version and 50-run cap,
with `"harness": "live"` and `"mode": "live"`. The dashboard can read it without
mixing live and fixture pass rates.

`.github/workflows/live.yml` runs the suite on weekdays at 10:30 UTC (15:30
PKT, after the trading session) and on manual dispatch. It never runs on pull
requests, has a 45-minute timeout, and commits only the results JSON on `main`
with `[skip ci]`. A live failure fails only the live workflow, so unit CI stays
green while the scraper breakage is visible.

## Limits and attribution

This suite detects breakage; it does not guarantee availability or correctness.
PSX pages are unofficial and can change without notice. The suite is
low-volume, sequential, and polite, but it is not a licensed data feed.

> Data sourced from the Pakistan Stock Exchange (PSX) and the PSX Data Portal.
> Delayed approximately 5 minutes. Not affiliated with, endorsed by, or licensed
> by PSX. Not investment advice.

See [`source-policy.md`](source-policy.md) for the accepted-risk decision,
attribution requirements, and rate limits.
