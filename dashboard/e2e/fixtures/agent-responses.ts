/**
 * Deterministic `/api/agent` bodies for the browser E2E suite.
 *
 * These are typed against the real wire contract so a contract change fails
 * type-checking instead of silently drifting from what the UI renders. No live
 * Gemini or MCP call is made in these tests.
 */

import type { AgentResponseBody } from "../../lib/agent-contract";

const hblMeta = {
  source: "PSX Data Portal",
  sourceUrl: "https://dps.psx.com.pk/company/HBL",
  dataTimestamp: "2026-12-03T00:00:00Z",
  disclaimer: "Not investment advice. Data may be delayed.",
};

export const hblSuccess: AgentResponseBody = {
  ok: true,
  turn: {
    answer:
      "HBL trades at a trailing P/E of 6.47, based on EPS TTM of 24.18 PKR.",
    toolCalls: [
      {
        name: "get_company_financials",
        arguments: { symbol: "HBL" },
        latencyMs: 418,
        cache: "hit",
        status: "ok",
      },
    ],
    results: [
      {
        tool: "get_company_financials",
        title: "Habib Bank Limited (HBL)",
        rows: [
          { label: "EPS TTM", value: "24.18 PKR" },
          { label: "P/E (TTM)", value: "6.47" },
        ],
        ...hblMeta,
      },
    ],
  },
  meta: hblMeta,
};

const cementMeta = {
  source: "PSX Data Portal",
  sourceUrl: "https://dps.psx.com.pk/sector/CEMENT",
  dataTimestamp: "2026-12-03T00:00:00Z",
  disclaimer: "Not investment advice. Data may be delayed.",
};

export const cementSuccess: AgentResponseBody = {
  ok: true,
  turn: {
    answer:
      "The cement sector is up 1.24% today, with LUCK and DGKC leading the movers.",
    toolCalls: [
      {
        name: "get_sector_performance",
        arguments: { sector: "CEMENT" },
        latencyMs: 512,
        cache: "miss",
        status: "ok",
      },
    ],
    results: [
      {
        tool: "get_sector_performance",
        title: "Cement sector",
        rows: [
          { label: "Sector change", value: "+1.24%", tone: "pos" },
          { label: "Top mover", value: "LUCK" },
        ],
        ...cementMeta,
      },
    ],
  },
  meta: cementMeta,
};

export const unknownSymbolFailure: AgentResponseBody = {
  ok: false,
  error: {
    kind: "unknown_symbol",
    message:
      "get_quote: Unknown symbol NOPE. Use search_symbol to resolve a company name first.",
  },
  toolCalls: [
    {
      name: "get_quote",
      arguments: { symbol: "NOPE" },
      latencyMs: 96,
      cache: "miss",
      status: "failed",
      errorKind: "unknown_symbol",
    },
  ],
  results: [],
};
