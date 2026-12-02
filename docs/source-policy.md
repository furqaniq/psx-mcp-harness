# Source, attribution, and quota policy

Status: **decided and signed off** (issue 010)
Decision date: **2026-12-01**
Maintainer: **furqaniq**
Scope: every external data source used by `psx-mcp`, the live reliability suite,
and the Gemini tool-use eval.

This page is the decision record for the PRD's open ToS/legal gate and the open
Gemini free-tier question. It is an engineering risk decision, not legal advice.
It must be updated before adding a source or before any commercial use.

## Executive decision

PSX's published legal notice prohibits dissemination, transmission, sale, and
commercial use of PSX market data without a PSX license. The maintainer has
reviewed that notice and has **accepted the risk of a public portfolio
deployment that serves live PSX data**. That acceptance is recorded here so the
decision is explicit rather than implied.

The project therefore runs in two modes:

| Mode | Decision | Conditions |
|---|---|---|
| Local, personal, non-commercial stdio use | **GO** | Attribution, disclaimer, polite rate limits, no resale |
| Public portfolio deployment with live PSX data | **GO under accepted risk** | Attribution, disclaimer, no resale or bulk export, rate limits, takedown readiness; no PSX affiliation claim |
| Public deployment presented as official, real-time, or licensed | **NO-GO** | PSX does not endorse this project |
| Redistribution, resale, or bulk export of PSX data | **NO-GO** | Requires a PSX market-data license |
| Third-party aggregator as a source | **NO-GO** | Only with written permission from the vendor |
| Daily low-volume live CI | **GO** | Derived results only, no raw payloads, no PR runs |
| Unattended Gemini eval | **GO** | Fixture-backed data only, hard request cap |

If PSX or an authorised vendor grants a license later, replace the accepted-risk
row with the license terms and re-sign this page.

## Source decisions

| Source | `robots.txt` | Terms decision | In the default source list? |
|---|---|---|---|
| PSX Data Portal (`dps.psx.com.pk`) | 404 (allow-all under RFC 9309) | Market-data legal notice prohibits unlicensed dissemination and commercial use; **accepted-risk public demo** | Yes (quotes, KSE-100, financials) |
| PSX main site (`www.psx.com.pk`) | Allow-all except `/cgi-bin/` | Terms restrict use to personal, non-commercial copies and prohibit robots/caching/redistribution; **accepted-risk cross-check only** | Yes (market-summary cross-check, issue 009) |
| Capital Stake | Allows public data-solutions pages | Commercial data vendor and PSX-authorised redistributor; reuse needs its license | **No** |
| Sarmaaya | Allow-all except enterprise plan pages | Terms prohibit bots, scrapers, copying, and distribution without written permission | **No** |
| Mettis Global | 404 | Subscription service with exchange/data fees; proprietary information | **No** |
| Yahoo Finance, Stooq, investing.com, and other generic aggregators | Not evaluated further | No free redistribution right for PSX data; unofficial APIs | **No** |

The build ships four PSX-backed source clients: `PSXPortalSource` (quotes),
`KSE100Source` (sector performance), `PSXFinancialsSource` (company financials),
and `PSXFilingsSource` (PDF filings; enrichment is opt-in). No third-party
aggregator is in the default source list, so the acceptance criterion "remove
any source that is not permitted" is satisfied by not admitting one. Adding any
aggregator later requires a new decision here and maintainer sign-off.

## Evidence

Captured on 2026-12-01. URLs are the public pages used for the decision.

### PSX Data Portal

- `https://dps.psx.com.pk/robots.txt` returns **HTTP 404**. RFC 9309 treats an
  unavailable `robots.txt` as allow-all; the client already implements that
  rule.
- The Data Portal **Terms of Use** state that data is for information and/or
  educational purposes, do not guarantee availability or accuracy, and display
  "Data delayed 5 minutes unless otherwise indicated. Data powered by Capital
  Stake."
- The **LEGAL NOTICE — UNAUTHORIZED USE OF PSX DATA** states:

  > any dissemination, transmission, sale, and commercial use of Market Data
  > feed (on a live or delayed basis), including but not limited to stock
  > prices, bids/asks, volumes, index levels, and any other information related
  > to the market data of Pakistan Stock Exchange Limited (PSX), through any
  > mode of communication … without acquiring respective rights/license from
  > the PSX is strictly prohibited.

- PSX's **Data Services & Vending** page adds that commercial usage of website
  data, "whether in the form of internal consumption or third-party sale as
  derived data", is prohibited without prior approval. It lists the vendors
  authorised to redistribute (Capital Stake, Mettis Global, Sarmaaya, and
  others) and states that even those clients remain subject to PSX's license.
- Market Data Team contact for a license: `marketdatarequest@psx.com.pk`.

### PSX main site

- `https://www.psx.com.pk/robots.txt` allows all user agents and disallows only
  `/cgi-bin/`.
- The **Terms of Use** allow "a single, unaltered … copy … for your personal,
  non-commercial use only" and then state:

  > Except if we give you prior written permission, use of any Web browsers
  > (other than generally available third-party browsers), engines, software,
  > spiders, robots, avatars, agents, tools or other devices or mechanisms to
  > navigate, search or determine the PSX Website is strictly prohibited.

- The same terms prohibit caching, framing, and redistribution, and require
  prior written permission for any use beyond the personal copy. This is why a
  second PSX surface is used only for a low-volume parser cross-check and never
  as a bulk mirror. The live suite parses the server-rendered
  `/market-summary/` page (one request per run) and reads its `data-srip` row
  attribute; it does not store or republish the page.

### Third-party aggregators

- **Capital Stake** (`capitalstake.com`) is the Data Portal's data provider and
  a PSX-authorised redistributor. Its `robots.txt` allows public data-solutions
  pages, but crawling permission is not a data license; its products are sold
  through data-solutions agreements.
- **Sarmaaya** (`sarmaaya.pk`) terms prohibit users from using "bots, automated
  systems, or scraping techniques to extract data" and from copying,
  reproducing, distributing, or creating derivative works without explicit
  written permission.
- **Mettis Global** (`mettisglobal.com`) is a subscription service; its terms
  describe proprietary information and exchange/data fees.
- No free aggregator was found with a right to redistribute PSX data. The
  cross-check therefore uses a second PSX surface, not a third party.

## Gemini free-tier limits

Verified on **2026-12-01** at:

- `https://ai.google.dev/gemini-api/docs/rate-limits`
- `https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite`
- `https://ai.google.dev/gemini-api/docs/pricing`

What is verified:

- `gemini-3.1-flash-lite` is available on the **Free tier** with free input and
  output tokens, and it supports **function calling**.
- Rate limits are measured on **requests per minute (RPM)**, **tokens per
  minute (TPM)**, and **requests per day (RPD)**, applied **per project**, not
  per API key. Exceeding any dimension returns `429 RESOURCE_EXHAUSTED`.
- RPD resets at **midnight Pacific time**.
- The docs no longer publish a static free-tier RPM/RPD table for standard
  models such as 3.1 Flash-Lite. They direct the developer to
  `https://aistudio.google.com/rate-limit`, which requires Google sign-in. The
  exact project limits could not be read anonymously on 2026-12-01, so they are
  **not asserted here**.
- Free-tier content is used by Google to improve its products. Paid-tier
  content is not.

Update on **2026-12-02**: during issue 011 verification,
`gemini-3.1-flash-lite` returned intermittent `503 UNAVAILABLE` (high demand)
while `gemini-3.5-flash-lite` accepted the same forced tool calls in about one
second. The eval default therefore moved to `gemini-3.5-flash-lite`;
`PSX_GEMINI_MODEL` can still pin 3.1. The request cap, one-run-per-day rule, and
fixture-backed data rule are unchanged. The maintainer must confirm 3.5's
free-tier status and the project's RPM/RPD in AI Studio before enabling the
scheduled workflow.

Operating rule for issue 011:

- The eval runs against **fixture-backed tool responses**, never live PSX data,
  so no market data is sent to Google's free tier.
- Hard cap: **at most 10 requests per run, one run per day, sequential calls,
  no more than two retries**. Calls are spaced by
  `PSX_GEMINI_MIN_INTERVAL_SECONDS` (default 12) to stay under the free-tier
  requests-per-minute cap. CI uses a **0.9 minimum pass rate** as a regression
  gate; every per-prompt failure is still recorded. A run guard reads
  `PSX_GEMINI_MAX_REQUESTS_PER_RUN` and refuses to exceed it.
- Before enabling the scheduled eval, read the project's RPM/RPD in AI Studio
  and set the cap to the lower of 10 requests or 10% of the daily limit. Record
  the observed limits and date in the eval results metadata.
- If the maintainer later wants live PSX data in the eval, use a paid tier whose
  terms do not allow product improvement, or obtain written permission; that is
  a new decision.

## Operating rules

### Attribution and disclaimer

Every public surface (MCP response metadata, README, dashboard, demo) must show:

> Data sourced from the Pakistan Stock Exchange (PSX) and the PSX Data Portal.
> Delayed approximately 5 minutes. Not affiliated with, endorsed by, or licensed
> by PSX. Not investment advice.

- Do not use PSX logos or trademarks, and do not imply endorsement.
- Keep the existing machine-readable disclaimer on every tool response.
- The README and dashboard footer must link to this policy.

### Rate and volume

- Reuse the issue 003 defaults: 20 s per-request timeout, 45 s per-call
  deadline, one transport retry, three attempts for `429`/`5xx`, one upstream
  request at a time.
- Quotes: 2-minute TTL. Financials and sector data: 24-hour TTL.
- Live CI: at most one run per day, at most the KSE-100 constituent set, manual
  dispatch allowed, **never on pull requests**. Commit only pass/fail, timings,
  and derived drift values; never raw pages or filings. Live runs write to
  `results/live/history.json`, separate from the fixture reliability history.
- Public server (issues 013-015): add a per-client/IP limit of 30 requests per
  minute and 500 per day, a global upstream concurrency of 1, and no bulk
  export endpoint. Cold starts are acceptable.
- PDF filing enrichment stays opt-in; it is slow and the largest payload.

### Fixtures

The committed HTML and PDF fixtures are retained for offline test fidelity.
They carry provenance, attribution, and a takedown note in
`fixtures/README.md`. If PSX requests removal, delete the affected fixture and
replace the test with a minimized or synthetic sample; the offline suite must
keep working.

## Go/no-go summary

| Question | Answer |
|---|---|
| Is public reliance on PSX data permitted by PSX's terms? | **No, not without a license.** The maintainer accepted the risk on 2026-12-01. |
| Can the project ship a public portfolio demo with live PSX data? | **Yes, under accepted risk**, with attribution, disclaimer, rate limits, and no resale or bulk export. |
| Can the live suite run unattended? | **Yes**, once per day at low volume, with derived results only. |
| Can the eval run unattended? | **Yes**, fixture-backed, at most 10 requests per run and one run per day. |
| Can a third-party aggregator be added? | **No**, not without written permission. |
| Can PSX data be resold or bulk-exported? | **No**, not without a PSX license. |

## Change control and review

Review this page when any of the following changes:

- a source is added, removed, or its terms/`robots.txt` change;
- the public deployment starts serving a new data class;
- the eval starts sending live data to a model provider;
- a commercial use, resale, or license is contemplated.

At minimum, re-verify the links and the Gemini limits every six months. Record
the date and the outcome below.

## Sign-off

Recorded from the maintainer's human-in-the-loop decisions on 2026-12-01:

1. Public portfolio deployment: **live PSX data, risk accepted**.
2. Live suite: **daily low-volume CI**.
3. Cross-check source: **second PSX surface** (main-site market summary vs Data
   Portal company page).
4. Fixtures: **keep real fixtures with provenance and takedown notes**.
5. Gemini eval: **fixture-backed, capped at 10 requests per run and one run per
   day**.

Signed off by: **furqaniq (maintainer)**, 2026-12-01.

## Revision history

| Date | Change | By |
|---|---|---|
| 2026-12-01 | Initial decision record: PSX accepted risk, daily live CI, second PSX surface, fixtures retained, fixture-backed Gemini eval | furqaniq |
| 2026-12-02 | Eval default moved from `gemini-3.1-flash-lite` to `gemini-3.5-flash-lite` after 3.1 returned intermittent 503 high-demand; cap and fixture-backed rules unchanged | furqaniq |
