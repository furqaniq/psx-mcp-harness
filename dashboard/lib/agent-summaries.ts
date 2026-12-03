/**
 * Validated-payload helpers for the agent proxy.
 *
 * Every MCP tool result is JSON parsed and checked for the shared envelope
 * (`{ ok: boolean, meta: { ... } }`) before it reaches the browser. The
 * summary functions turn those payloads into the human-readable slip rows the
 * chat renders; they never expose a raw MCP wire log.
 */

import type {
  AgentCacheState,
  AgentMeta,
  AgentResult,
  AgentResultRow,
} from "./agent-contract";
import { isRecord } from "./agent-contract";

const FALLBACK_DISCLAIMER =
  "Not investment advice. Data may be delayed and is provided for informational purposes only.";

export type ParsedToolPayload =
  | { ok: true; payload: Record<string, unknown> }
  | { ok: false; kind: "invalid_payload"; message: string };

export function parseToolPayload(raw: unknown): ParsedToolPayload {
  let value = raw;
  if (typeof value === "string") {
    try {
      value = JSON.parse(value);
    } catch {
      return {
        ok: false,
        kind: "invalid_payload",
        message: "Tool returned text that is not valid JSON.",
      };
    }
  }
  if (!isRecord(value)) {
    return {
      ok: false,
      kind: "invalid_payload",
      message: "Tool result is not a JSON object.",
    };
  }
  if (typeof value.ok !== "boolean") {
    return {
      ok: false,
      kind: "invalid_payload",
      message: "Tool result is missing the required boolean `ok` field.",
    };
  }
  return { ok: true, payload: value };
}

export function payloadError(payload: Record<string, unknown>): {
  kind: string;
  message: string;
} {
  const error = isRecord(payload.error) ? payload.error : {};
  const kind =
    typeof error.kind === "string" && error.kind.trim()
      ? error.kind
      : "tool_error";
  const message =
    typeof error.message === "string" && error.message.trim()
      ? error.message
      : "The tool reported a failure without a message.";
  return { kind, message };
}

export function deriveCache(payload: Record<string, unknown>): AgentCacheState {
  const meta = isRecord(payload.meta) ? payload.meta : {};
  const cache = isRecord(meta.cache) ? meta.cache : {};
  const status = cache.status;
  if (status === "hit" || status === "miss" || status === "stale") {
    return status;
  }
  return "n/a";
}

export function deriveMeta(payload: Record<string, unknown>): AgentMeta {
  const meta = isRecord(payload.meta) ? payload.meta : {};
  const source = isRecord(meta.source) ? meta.source : {};
  const disclaimer = isRecord(meta.disclaimer) ? meta.disclaimer : {};
  const entityTimestamp = firstString(
    isRecord(payload.quote) ? payload.quote.data_timestamp : undefined,
    isRecord(payload.financials) ? payload.financials.data_timestamp : undefined,
    isRecord(payload.performance) ? payload.performance.data_timestamp : undefined,
  );

  return {
    source: firstString(source.name, "PSX MCP"),
    sourceUrl: safeHttpUrl(firstString(source.url, "")),
    dataTimestamp: firstString(
      meta.data_timestamp,
      meta.dataTimestamp,
      entityTimestamp,
      meta.fetched_at,
      meta.fetchedAt,
      "n/a",
    ),
    disclaimer: firstString(disclaimer.text, FALLBACK_DISCLAIMER),
  };
}

export function summarizeTool(
  tool: string,
  payload: Record<string, unknown>,
): AgentResult {
  const meta = deriveMeta(payload);
  const base = {
    tool,
    source: meta.source,
    sourceUrl: meta.sourceUrl,
    dataTimestamp: meta.dataTimestamp,
    disclaimer: meta.disclaimer,
  };

  if (tool === "get_quote") {
    const quote = isRecord(payload.quote) ? payload.quote : {};
    const symbol = stringValue(quote.symbol);
    const name = stringValue(quote.name);
    return {
      ...base,
      title: name ? `${name}${symbol ? ` (${symbol})` : ""}` : `Quote ${symbol}`,
      rows: [
        row("symbol", symbol),
        row("name", name),
        row("price", money(quote.price)),
        row("change", signed(quote.change), toneFor(quote.change)),
        row("change %", signedPercent(quote.change_percent), toneFor(quote.change_percent)),
        row("open", number(quote.open)),
        row("high", number(quote.high)),
        row("low", number(quote.low)),
        row("volume", integer(quote.volume)),
        row("as of", meta.dataTimestamp),
        row("source", meta.source),
      ],
    };
  }

  if (tool === "get_company_financials") {
    const financials = isRecord(payload.financials) ? payload.financials : {};
    const symbol = stringValue(financials.symbol);
    const name = stringValue(financials.name);
    const quarterLabel = stringValue(financials.eps_latest_quarter_label);
    return {
      ...base,
      title: name ? `${name}${symbol ? ` (${symbol})` : ""}` : "Company financials",
      rows: [
        row("symbol", symbol),
        row("EPS TTM", money(financials.eps_ttm)),
        row(
          quarterLabel ? `latest-quarter EPS (${quarterLabel})` : "latest-quarter EPS",
          money(financials.eps_latest_quarter),
        ),
        row("P/E (TTM)", number(financials.pe_ratio_ttm)),
        row("market cap", marketCap(financials.market_cap)),
        row("sector", stringValue(financials.sector)),
        row("source", meta.source),
      ],
    };
  }

  if (tool === "get_sector_performance") {
    const performance = isRecord(payload.performance) ? payload.performance : {};
    const sector = stringValue(performance.sector);
    return {
      ...base,
      title: sector ? `Sector — ${sector}` : "Sector performance",
      rows: [
        row("sector", sector),
        row("advancers", integer(performance.advancers)),
        row("decliners", integer(performance.decliners)),
        row("unchanged", integer(performance.unchanged)),
        row("top gainers", movers(performance.top_gainers), "pos"),
        row("top losers", movers(performance.top_losers), "neg"),
        row("total volume", integer(performance.total_volume)),
        row("source", meta.source),
      ],
    };
  }

  if (tool === "search_symbol") {
    const matches = Array.isArray(payload.results) ? payload.results : [];
    const top = matches.slice(0, 3);
    return {
      ...base,
      title: `Search — “${stringValue(payload.query)}”`,
      rows: [
        row("query", stringValue(payload.query)),
        row("count", integer(payload.count)),
        ...(top.length > 0
          ? top.map((match, index) => {
              const entry = isRecord(match) ? match : {};
              return row(
                index === 0 ? "top matches" : "",
                `${stringValue(entry.symbol)} · ${stringValue(entry.name)} · ${number(
                  entry.score,
                )}`,
              );
            })
          : [row("top matches", "no matches")]),
        row("source", meta.source),
      ],
    };
  }

  if (tool === "list_sectors") {
    const sectors = Array.isArray(payload.sectors)
      ? payload.sectors.filter((value): value is string => typeof value === "string")
      : [];
    return {
      ...base,
      title: "Sectors",
      rows: [
        row("count", integer(payload.count)),
        row("sectors", sectors.length > 0 ? sectors.join(", ") : "none"),
        row("source", meta.source),
      ],
    };
  }

  return {
    ...base,
    title: tool,
    rows: [row("tool", tool), row("status", stringValue(payload.ok))],
  };
}

function row(
  label: string,
  value: string,
  tone?: AgentResultRow["tone"],
): AgentResultRow {
  return tone ? { label, value, tone } : { label, value };
}

function safeHttpUrl(value: string): string {
  if (!value) {
    return "";
  }
  try {
    const url = new URL(value);
    return url.protocol === "http:" || url.protocol === "https:" ? value : "";
  } catch {
    return "";
  }
}

function firstString(...values: unknown[]): string {
  for (const value of values) {
    if (typeof value === "string" && value.trim()) {
      return value;
    }
    if (typeof value === "number" && Number.isFinite(value)) {
      return String(value);
    }
  }
  return "";
}

function stringValue(value: unknown): string {
  if (typeof value === "string") {
    return value;
  }
  if (typeof value === "number" && Number.isFinite(value)) {
    return String(value);
  }
  if (typeof value === "boolean") {
    return value ? "true" : "false";
  }
  return "n/a";
}

function numberValue(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function number(value: unknown): string {
  const parsed = numberValue(value);
  if (parsed === null) {
    return "n/a";
  }
  return new Intl.NumberFormat("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(parsed);
}

function signed(value: unknown): string {
  const parsed = numberValue(value);
  if (parsed === null) {
    return "n/a";
  }
  const formatted = number(parsed);
  return parsed > 0 ? `+${formatted}` : formatted;
}

function signedPercent(value: unknown): string {
  const parsed = numberValue(value);
  if (parsed === null) {
    return "n/a";
  }
  const formatted = number(parsed);
  return parsed > 0 ? `+${formatted}%` : `${formatted}%`;
}

function integer(value: unknown): string {
  const parsed = numberValue(value);
  if (parsed === null) {
    return "n/a";
  }
  return new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 }).format(parsed);
}

function money(value: unknown): string {
  const parsed = numberValue(value);
  return parsed === null ? "n/a" : `${number(parsed)} PKR`;
}

function marketCap(value: unknown): string {
  const parsed = numberValue(value);
  if (parsed === null) {
    return "n/a";
  }
  if (Math.abs(parsed) >= 1_000_000_000) {
    return `${(parsed / 1_000_000_000).toFixed(1)} B PKR`;
  }
  if (Math.abs(parsed) >= 1_000_000) {
    return `${(parsed / 1_000_000).toFixed(1)} M PKR`;
  }
  return `${integer(parsed)} PKR`;
}

function movers(value: unknown): string {
  if (!Array.isArray(value) || value.length === 0) {
    return "none";
  }
  return value
    .slice(0, 3)
    .map((mover) => {
      const entry = isRecord(mover) ? mover : {};
      const symbol = stringValue(entry.symbol);
      const change = signedPercent(entry.change_percent);
      return change === "n/a" ? symbol : `${symbol} ${change}`;
    })
    .join(" · ");
}

function toneFor(value: unknown): AgentResultRow["tone"] {
  const parsed = numberValue(value);
  if (parsed === null || parsed === 0) {
    return "neutral";
  }
  return parsed > 0 ? "pos" : "neg";
}
