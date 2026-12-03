import { describe, expect, it } from "vitest";
import {
  deriveCache,
  deriveMeta,
  parseToolPayload,
  payloadError,
  summarizeTool,
} from "./agent-summaries";

const meta = {
  source: { name: "PSX Data Portal", url: "https://dps.psx.com.pk" },
  dataTimestamp: "2026-11-25T14:29:00Z",
  cache: { status: "hit" },
  disclaimer: { text: "Not investment advice. Data may be delayed." },
};

function labels(
  result: ReturnType<typeof summarizeTool>,
): string[] {
  return result.rows.map((row) => row.label).filter(Boolean);
}

function value(
  result: ReturnType<typeof summarizeTool>,
  label: string,
): string | undefined {
  return result.rows.find((row) => row.label === label)?.value;
}

describe("parseToolPayload", () => {
  it("accepts a JSON string and an object with a boolean ok", () => {
    expect(parseToolPayload('{"ok":true}')).toEqual({
      ok: true,
      payload: { ok: true },
    });
    expect(parseToolPayload({ ok: false })).toEqual({
      ok: true,
      payload: { ok: false },
    });
  });

  it("rejects malformed JSON, non-objects, and a missing ok field", () => {
    for (const raw of ["{ broken", 3, null, [1, 2], { nope: true }]) {
      const parsed = parseToolPayload(raw);
      expect(parsed.ok).toBe(false);
      if (!parsed.ok) {
        expect(parsed.kind).toBe("invalid_payload");
        expect(parsed.message.length).toBeGreaterThan(0);
      }
    }
  });
});

describe("payloadError", () => {
  it("reads the typed error from an ok:false payload", () => {
    expect(
      payloadError({
        ok: false,
        error: { kind: "unknown_symbol", message: "Unknown symbol NOPE." },
      }),
    ).toEqual({ kind: "unknown_symbol", message: "Unknown symbol NOPE." });
  });

  it("falls back to tool_error when the error block is malformed", () => {
    expect(payloadError({ ok: false })).toEqual({
      kind: "tool_error",
      message: "The tool reported a failure without a message.",
    });
  });
});

describe("deriveCache and deriveMeta", () => {
  it("derives the cache state and provenance from meta", () => {
    const payload = { ok: true, meta };
    expect(deriveCache(payload)).toBe("hit");
    expect(deriveMeta(payload)).toEqual({
      source: "PSX Data Portal",
      sourceUrl: "https://dps.psx.com.pk",
      dataTimestamp: "2026-11-25T14:29:00Z",
      disclaimer: "Not investment advice. Data may be delayed.",
    });
  });

  it("returns n/a and fallbacks when meta or cache is missing", () => {
    const payload = {
      ok: true,
      quote: { data_timestamp: "2026-11-25T14:00:00Z" },
    };
    expect(deriveCache(payload)).toBe("n/a");
    expect(deriveMeta(payload)).toMatchObject({
      source: "PSX MCP",
      dataTimestamp: "2026-11-25T14:00:00Z",
    });
    expect(deriveMeta(payload).disclaimer.length).toBeGreaterThan(0);
  });

  it("prefers the source data timestamp over the fetch time", () => {
    const payload = {
      ok: true,
      meta: {
        source: { name: "PSX Data Portal", url: "https://dps.psx.com.pk" },
        fetched_at: "2026-12-03T14:33:33.401563Z",
        data_timestamp: "2026-11-29T08:05:23Z",
        disclaimer: { text: "Not investment advice." },
      },
    };

    expect(deriveMeta(payload).dataTimestamp).toBe("2026-11-29T08:05:23Z");
  });

  it("falls back to the fetch time when the source has no data timestamp", () => {
    const payload = {
      ok: true,
      meta: {
        source: { name: "PSX Data Portal", url: "https://dps.psx.com.pk" },
        fetched_at: "2026-12-03T14:33:33.401563Z",
        data_timestamp: null,
        disclaimer: { text: "Not investment advice." },
      },
    };

    expect(deriveMeta(payload).dataTimestamp).toBe(
      "2026-12-03T14:33:33.401563Z",
    );
  });

  it("does not turn a non-http source URL into a link target", () => {
    const payload = {
      ok: true,
      meta: {
        source: { name: "Untrusted", url: "javascript:alert(1)" },
        data_timestamp: "2026-11-29T08:05:23Z",
        disclaimer: { text: "Not investment advice." },
      },
    };

    expect(deriveMeta(payload).sourceUrl).toBe("");
  });
});

describe("summarizeTool", () => {
  it("summarizes a quote", () => {
    const result = summarizeTool("get_quote", {
      ok: true,
      quote: {
        symbol: "OGDC",
        name: "Oil & Gas Development Company",
        sector: "OIL AND GAS",
        price: 142.55,
        change: 3.2,
        change_percent: 2.3,
        open: 139.8,
        high: 143.1,
        low: 139.4,
        volume: 4_812_900,
        previous_close: 139.35,
        data_timestamp: "2026-11-25T14:29:00Z",
      },
      meta,
    });

    expect(result.tool).toBe("get_quote");
    expect(result.title).toContain("OGDC");
    expect(labels(result)).toEqual(
      expect.arrayContaining([
        "symbol",
        "name",
        "price",
        "change",
        "change %",
        "open",
        "high",
        "low",
        "volume",
        "as of",
        "source",
      ]),
    );
    expect(value(result, "price")).toBe("142.55 PKR");
    expect(value(result, "change")).toBe("+3.20");
    expect(value(result, "change %")).toBe("+2.30%");
    expect(value(result, "volume")).toBe("4,812,900");
    expect(value(result, "source")).toBe("PSX Data Portal");
  });

  it("summarizes company financials", () => {
    const result = summarizeTool("get_company_financials", {
      ok: true,
      financials: {
        symbol: "HBL",
        name: "Habib Bank Limited",
        sector: "COMMERCIAL BANKS",
        eps_ttm: 24.18,
        eps_latest_quarter: 6.4,
        eps_latest_quarter_label: "Q3 2026",
        pe_ratio_ttm: 5.3,
        market_cap: 188_400_000_000,
        data_timestamp: "2026-11-24T00:00:00Z",
      },
      meta,
    });

    expect(result.title).toContain("HBL");
    expect(value(result, "EPS TTM")).toBe("24.18 PKR");
    expect(value(result, "latest-quarter EPS (Q3 2026)")).toBe("6.40 PKR");
    expect(value(result, "P/E (TTM)")).toBe("5.30");
    expect(value(result, "market cap")).toBe("188.4 B PKR");
    expect(value(result, "sector")).toBe("COMMERCIAL BANKS");
    expect(value(result, "source")).toBe("PSX Data Portal");
  });

  it("summarizes sector performance", () => {
    const result = summarizeTool("get_sector_performance", {
      ok: true,
      performance: {
        sector: "CEMENT",
        constituent_count: 24,
        advancers: 18,
        decliners: 6,
        unchanged: 0,
        weighted_change_percent: 0.68,
        total_volume: 91_200_000,
        top_gainers: [
          { symbol: "LUCK", change_percent: 1.15 },
          { symbol: "MLCF", change_percent: 1.9 },
        ],
        top_losers: [{ symbol: "PIOC", change_percent: -0.4 }],
      },
      meta,
    });

    expect(result.title).toBe("Sector — CEMENT");
    expect(value(result, "advancers")).toBe("18");
    expect(value(result, "decliners")).toBe("6");
    expect(value(result, "unchanged")).toBe("0");
    expect(value(result, "top gainers")).toBe("LUCK +1.15% · MLCF +1.90%");
    expect(value(result, "top losers")).toBe("PIOC -0.40%");
    expect(value(result, "total volume")).toBe("91,200,000");
  });

  it("summarizes symbol search results", () => {
    const result = summarizeTool("search_symbol", {
      ok: true,
      query: "meezan bank",
      count: 2,
      results: [
        { symbol: "MEBL", name: "Meezan Bank Limited", score: 0.98 },
        { symbol: "BAHL", name: "Bank Al Habib Limited", score: 0.41 },
      ],
      meta,
    });

    expect(result.title).toContain("meezan bank");
    expect(value(result, "query")).toBe("meezan bank");
    expect(value(result, "count")).toBe("2");
    expect(value(result, "top matches")).toContain("MEBL");
    expect(value(result, "top matches")).toContain("Meezan Bank Limited");
  });

  it("summarizes the sector list", () => {
    const result = summarizeTool("list_sectors", {
      ok: true,
      count: 3,
      sectors: ["AUTOMOBILE", "CEMENT", "FERTILIZER"],
      meta,
    });

    expect(value(result, "count")).toBe("3");
    expect(value(result, "sectors")).toBe("AUTOMOBILE, CEMENT, FERTILIZER");
  });

  it("returns a typed error for ok:false payloads", () => {
    const parsed = parseToolPayload({
      ok: false,
      error: { kind: "unknown_sector", message: "No such sector." },
    });
    expect(parsed.ok).toBe(true);
    if (parsed.ok) {
      expect(payloadError(parsed.payload)).toEqual({
        kind: "unknown_sector",
        message: "No such sector.",
      });
    }
  });
});
