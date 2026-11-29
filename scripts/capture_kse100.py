"""Capture the canonical KSE-100 symbol index.

Fetches the public KSE-100 constituents table once, then — politely, one
request at a time with a short delay — each constituent's company page for its
sector. Writes the raw index markup to ``fixtures/psx_portal/kse100.html`` for
provenance and the normalized runtime dataset to
``src/psx_mcp/data/kse100.json``.

Run from the repository root::

    uv run python scripts/capture_kse100.py
    uv run python scripts/capture_kse100.py --no-sectors

A sector that cannot be read is recorded as ``null``; sectors are never
inferred or invented.
"""

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
INDEX_URL = "https://dps.psx.com.pk/indices/KSE100"
COMPANY_URL = "https://dps.psx.com.pk/company/{symbol}"
USER_AGENT = "psx-mcp/0.1 (+https://github.com/furqaniq/psx-mcp-harness)"
RAW_FIXTURE = ROOT / "fixtures" / "psx_portal" / "kse100.html"
DATASET = ROOT / "src" / "psx_mcp" / "data" / "kse100.json"
REQUEST_DELAY_SECONDS = 0.3
EXPECTED_ROWS = 100


def parse_constituents(html: str) -> list[dict[str, str | None]]:
    """Turn the constituents table into symbol/name/sector records."""
    soup = BeautifulSoup(html, "html.parser")
    records: list[dict[str, str | None]] = []
    for row in soup.select("tbody tr"):
        link = row.select_one("a.tbl__symbol")
        cells = row.find_all("td")
        if link is None or len(cells) < 2:
            continue
        symbol = link.get_text(strip=True)
        name = cells[1].get_text(" ", strip=True)
        if symbol and name:
            records.append({"symbol": symbol, "name": name, "sector": None})
    return records


def fetch_sector(client: httpx.Client, symbol: str) -> str | None:
    """Return the company page's sector, or ``None`` if it cannot be read."""
    try:
        response = client.get(COMPANY_URL.format(symbol=symbol))
        response.raise_for_status()
    except httpx.HTTPError as exc:
        print(f"  {symbol}: sector unavailable ({exc})", file=sys.stderr)
        return None

    element = BeautifulSoup(response.text, "html.parser").select_one(".quote__sector span")
    if element is None:
        print(f"  {symbol}: no .quote__sector span", file=sys.stderr)
        return None
    sector = element.get_text(" ", strip=True)
    return sector or None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-sectors",
        action="store_true",
        help="refresh only the ticker list and keep sectors already in the dataset",
    )
    args = parser.parse_args()

    previous = {}
    if DATASET.exists():
        previous = {row["symbol"]: row for row in json.loads(DATASET.read_text("utf-8"))["symbols"]}

    with httpx.Client(
        headers={"User-Agent": USER_AGENT, "Accept": "text/html"},
        timeout=30.0,
        follow_redirects=True,
    ) as client:
        index_response = client.get(INDEX_URL)
        index_response.raise_for_status()
        RAW_FIXTURE.parent.mkdir(parents=True, exist_ok=True)
        RAW_FIXTURE.write_text(index_response.text, encoding="utf-8")

        records = parse_constituents(index_response.text)
        if len(records) != EXPECTED_ROWS:
            raise SystemExit(
                f"expected {EXPECTED_ROWS} constituents, parsed {len(records)}; dataset not written"
            )

        if not args.no_sectors:
            for record in records:
                time.sleep(REQUEST_DELAY_SECONDS)
                record["sector"] = fetch_sector(client, str(record["symbol"]))
        else:
            for record in records:
                record["sector"] = previous.get(str(record["symbol"]), {}).get("sector")

    captured_at = datetime.now(UTC).replace(microsecond=0)
    captured_sectors = sum(1 for record in records if record["sector"])
    dataset = {
        "version": captured_at.date().isoformat(),
        "captured_at": captured_at.isoformat().replace("+00:00", "Z"),
        "row_count": len(records),
        "sectors_captured": captured_sectors,
        "sources": {
            "constituents": INDEX_URL,
            "sectors": COMPANY_URL.format(symbol="<SYMBOL>"),
        },
        "notes": (
            "KSE-100 constituents captured from the PSX Data Portal index page. "
            "Sectors come from each company page's .quote__sector span; null means "
            "the sector could not be read and was not inferred."
        ),
        "symbols": records,
    }

    DATASET.parent.mkdir(parents=True, exist_ok=True)
    DATASET.write_text(json.dumps(dataset, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {DATASET.relative_to(ROOT)}: {len(records)} symbols, {captured_sectors} sectors")


if __name__ == "__main__":
    main()
