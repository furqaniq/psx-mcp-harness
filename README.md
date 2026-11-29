# psx-mcp

An MCP server that exposes Pakistan Stock Exchange data to LLM clients over
stdio. The current v0.1 slice ships two tools — `get_quote(symbol)` and
`search_symbol(query)` — with typed domain contracts, source metadata,
freshness disclosure, and machine-readable errors.

> Not investment advice. Data may be delayed and is provided for informational
> purposes only.

## Requirements

- Python 3.12+
- [`uv`](https://docs.astral.sh/uv/)

## Setup

```bash
uv sync
```

## Commands

| Purpose | Command |
|---|---|
| Run the stdio MCP server | `uv run psx-mcp` |
| Run the offline test suite | `uv run pytest` |
| Lint | `uv run ruff check .` |
| Check formatting | `uv run ruff format --check .` |
| Format | `uv run ruff format .` |
| Type-check | `uv run mypy src` |

Tests are fixture-backed and make no network requests.

## Connect an MCP client

`uv run psx-mcp` speaks MCP over stdio. Example Claude Desktop / Claude Code
configuration (use an absolute path to this checkout):

```json
{
  "mcpServers": {
    "psx": {
      "command": "uv",
      "args": ["--directory", "/absolute/path/to/psx-mcp-harness", "run", "psx-mcp"]
    }
  }
}
```

## Tool contract

### `get_quote(symbol: str)`

Returns the last-session quote for one PSX ticker. `symbol` is
case-insensitive; surrounding whitespace is ignored.

Every response is a single envelope: `ok`, `quote`, `error`, `meta`. Exactly
one of `quote` and `error` is populated. Errors never contain a defaulted or
fabricated quote.

Successful response (abridged):

```json
{
  "ok": true,
  "quote": {
    "symbol": "OGDC",
    "name": "Oil & Gas Development Company Limited",
    "sector": "OIL & GAS EXPLORATION COMPANIES",
    "price": 310.02,
    "change": -0.33,
    "change_percent": -0.11,
    "open": 310.38,
    "high": 311.55,
    "low": 309.05,
    "volume": 1209498,
    "previous_close": 310.35,
    "data_timestamp": "2026-11-27T16:49:00+05:00"
  },
  "error": null,
  "meta": {
    "source": {
      "name": "PSX Data Portal",
      "url": "https://dps.psx.com.pk/company/OGDC"
    },
    "fetched_at": "2026-11-29T07:00:00Z",
    "data_timestamp": "2026-11-27T16:49:00+05:00",
    "data_age_seconds": 155460,
    "is_stale": true,
    "freshness_note": "Data is more than 1 day old; the market is likely closed or the source is stale.",
    "disclaimer": {
      "not_investment_advice": true,
      "data_may_be_delayed": true,
      "text": "Not investment advice. Data may be delayed and is provided for informational purposes only."
    }
  }
}
```

| Field | Meaning |
|---|---|
| `price` | Last traded price (PKR) |
| `change` / `change_percent` | Absolute and percent change from the previous close |
| `open`, `high`, `low` | Session OHLC |
| `volume` | Shares traded |
| `previous_close` | Prior session's closing price |
| `data_timestamp` | When the source says the data is from (Asia/Karachi) |
| `meta.fetched_at` | When this server made the request (UTC) |
| `meta.freshness_note` / `meta.is_stale` | Human note and machine flag describing staleness |
| `meta.source` | Source name and endpoint |
| `meta.disclaimer` | Not-investment-advice / delayed-data disclosure |

Freshness compares `data_timestamp` with `fetched_at`; a quote older than 15
minutes is flagged stale, and the note explains the likely reason (market
closed or source stale).

Typed error response:

```json
{
  "ok": false,
  "quote": null,
  "error": {
    "kind": "unknown_symbol",
    "message": "Symbol 'NOSUCH' was not found on the PSX Data Portal."
  },
  "meta": {
    "source": {
      "name": "PSX Data Portal",
      "url": "https://dps.psx.com.pk/company/NOSUCH"
    },
    "fetched_at": "2026-11-29T07:00:00Z",
    "data_timestamp": null,
    "disclaimer": {
      "not_investment_advice": true,
      "data_may_be_delayed": true,
      "text": "Not investment advice. Data may be delayed and is provided for informational purposes only."
    }
  }
}
```

| `error.kind` | Cause | Retryable |
|---|---|---|
| `unknown_symbol` | Empty input, 404, a page without a quote block, or a page for another ticker | No — check the ticker |
| `source_unavailable` | Network error, timeout, or non-404 HTTP failure from the source | Yes — later |
| `parse_failure` | Page loaded but a required quote field is missing or unparseable | No — source changed; fix the client |

### `search_symbol(query: str)`

Resolves a ticker or company name to KSE-100 symbols, offline, from a committed
snapshot of the index. `query` is case-insensitive, and `&`, punctuation, and
extra whitespace are normalized (`Oil and Gas Development` matches
`Oil & Gas Development Company Limited`).

```json
{
  "ok": true,
  "query": "mezan bank",
  "results": [
    {
      "symbol": "MEBL",
      "name": "Meezan Bank Limited",
      "sector": "COMMERCIAL BANKS",
      "match_type": "fuzzy",
      "score": 0.9524
    }
  ],
  "count": 1,
  "error": null,
  "meta": {
    "source": {
      "name": "PSX Data Portal (KSE-100 index snapshot)",
      "url": "https://dps.psx.com.pk/indices/KSE100"
    },
    "fetched_at": "2026-12-01T09:00:00Z",
    "data_timestamp": "2026-11-29T08:05:23Z",
    "data_age_seconds": 176077,
    "is_stale": false,
    "freshness_note": "Symbol index snapshot 2026-11-29 (100 KSE-100 constituents), captured 2026-11-29.",
    "disclaimer": {
      "not_investment_advice": true,
      "data_may_be_delayed": true,
      "text": "Not investment advice. Data may be delayed and is provided for informational purposes only."
    }
  }
}
```

| `match_type` | Meaning | Example |
|---|---|---|
| `exact_ticker` | The query is the ticker | `OGDC` |
| `ticker_prefix` | The ticker starts with the query | `HB` → HBL, HUBC |
| `name_prefix` | The normalised company name starts with the query | `meezan bank` → MEBL |
| `fuzzy` | `difflib` similarity ≥ 0.75 against the name or its suffix-free core | `mezan bank` → MEBL |

Ranking is tier first (`exact_ticker` > `ticker_prefix` > `name_prefix` >
`fuzzy`), then `score` descending, then ticker ascending, so ties are
deterministic. `score` is local to its tier: prefix coverage for prefix
matches, and the similarity ratio for fuzzy matches. At most 10 results are
returned.

An unknown, blank, or gibberish query returns `ok: true` with `results: []`,
`count: 0`, and `error: null` — never a guessed ticker. The snapshot's
`data_timestamp` is its capture date; a snapshot older than 180 days is marked
`is_stale` with a note to refresh it.

## Data source

Quotes come from the PSX Data Portal's server-rendered company page,
`https://dps.psx.com.pk/company/<SYMBOL>`, treated as unofficial and unstable.
The portal's historical JSON endpoints (`/market-watch`, `/symbols`,
`/timeseries/...`) return 404 as of 2026-11-29, so the client parses the HTML
quote block instead. All selectors and raw markup are confined to
`src/psx_mcp/sources/psx_portal.py`; the tool layer only sees validated domain
models. PSX publishes a legal notice restricting unauthorised redistribution of
market data — production reliance is gated on the ToS review tracked in
`issues/010-source-tos-quota-gate.md`.

Symbol search reads `src/psx_mcp/data/kse100.json`, a committed KSE-100
snapshot (100 constituents, version 2026-11-29) loaded through
`importlib.resources`, so no network call is made at search time. Refresh it
with `uv run python scripts/capture_kse100.py`; see `fixtures/README.md` for
provenance and the sector-capture policy.

## Tests and fixtures

`tests/` exercises the tools through FastMCP's in-process client, so schemas and
metadata are asserted on the real wire payload. Quote HTTP responses are
replayed with `respx` from a captured company page at
`fixtures/psx_portal/company_OGDC.html`. Symbol search is tested against the
committed index itself, including exact, prefix, fuzzy, typo, unknown, and
tie-breaking cases. See `fixtures/README.md` for URLs, capture dates, and
selector maps.
