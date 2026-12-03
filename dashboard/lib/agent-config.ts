import "server-only";

/**
 * Server-only agent configuration.
 *
 * Environment variables are read per request rather than at module load so
 * `next build` succeeds without secrets. Nothing in this module may be imported
 * from a client component; the `server-only` guard makes that a build error.
 */

import type { AgentConfig, AgentConfigResult } from "./agent-contract";
import {
  AGENT_DEFAULT_MODEL,
  AGENT_DEFAULT_TIMEOUT_MS,
} from "./agent-contract";

export function loadAgentConfig(
  env: Record<string, string | undefined> = process.env,
): AgentConfigResult {
  const apiKey = env.GEMINI_API_KEY?.trim();
  if (!apiKey) {
    return notConfigured("GEMINI_API_KEY is not configured on the server.");
  }

  const mcpUrl = env.PSX_MCP_URL?.trim();
  if (!mcpUrl) {
    return notConfigured(
      "PSX_MCP_URL is not configured on the server (expected a full MCP endpoint such as http://127.0.0.1:8000/mcp).",
    );
  }

  let parsed: URL;
  try {
    parsed = new URL(mcpUrl);
  } catch {
    return notConfigured(
      "PSX_MCP_URL is not a valid absolute URL (expected a full MCP endpoint such as http://127.0.0.1:8000/mcp).",
    );
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    return notConfigured("PSX_MCP_URL must use http or https.");
  }

  const rawTimeout = env.PSX_AGENT_TIMEOUT_MS?.trim();
  let timeoutMs = AGENT_DEFAULT_TIMEOUT_MS;
  if (rawTimeout) {
    const parsedTimeout = Number(rawTimeout);
    if (!Number.isInteger(parsedTimeout) || parsedTimeout < 1) {
      return notConfigured(
        "PSX_AGENT_TIMEOUT_MS must be a positive integer number of milliseconds.",
      );
    }
    timeoutMs = parsedTimeout;
  }

  const authToken = env.PSX_MCP_AUTH_TOKEN?.trim();
  return {
    ok: true,
    config: {
      apiKey,
      mcpUrl,
      ...(authToken ? { mcpAuthToken: authToken } : {}),
      model: env.PSX_AGENT_MODEL?.trim() || AGENT_DEFAULT_MODEL,
      timeoutMs,
    },
  };
}

function notConfigured(message: string): AgentConfigResult {
  return { ok: false, kind: "not_configured", message };
}
