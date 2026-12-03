import { defineConfig } from "@playwright/test";
import os from "node:os";
import path from "node:path";

/**
 * Deterministic dashboard E2E.
 *
 * `node scripts/prepare-e2e.mjs` builds two throwaway production copies in the
 * OS temp directory (a fixture-backed main build and a missing-results build).
 * Both servers are started from those copies, so the real `dashboard/.next`
 * and the tracked `next-env.d.ts` / `tsconfig.json` are never rewritten.
 */

const mainBuildDir = path.join(os.tmpdir(), "psx-mcp-e2e-main");
const emptyBuildDir = path.join(os.tmpdir(), "psx-mcp-e2e-empty");

const ci = Boolean(process.env.CI);

export default defineConfig({
  testDir: "./e2e",
  timeout: 30_000,
  expect: { timeout: 10_000 },
  forbidOnly: ci,
  retries: ci ? 1 : 0,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    trace: "on-first-retry",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "main",
      testMatch: /(status|agent|secrets)\.spec\.ts/,
      use: { baseURL: "http://127.0.0.1:3100" },
    },
    {
      name: "empty",
      testMatch: /empty\.spec\.ts/,
      use: { baseURL: "http://127.0.0.1:3101" },
    },
  ],
  webServer: [
    {
      command: `cd "${mainBuildDir}" && npm run start -- -p 3100`,
      url: "http://127.0.0.1:3100",
      reuseExistingServer: !ci,
      timeout: 120_000,
      env: {
        NEXT_TELEMETRY_DISABLED: "1",
        // Placeholders only. The real values never reach this suite, and the
        // MCP endpoint is deliberately unreachable so the proxy fails offline.
        GEMINI_API_KEY: "e2e-placeholder-gemini-key",
        PSX_MCP_AUTH_TOKEN: "e2e-placeholder-mcp-token",
        PSX_MCP_URL: "http://127.0.0.1:9/mcp",
        PSX_AGENT_TIMEOUT_MS: "2000",
      },
    },
    {
      command: `cd "${emptyBuildDir}" && npm run start -- -p 3101`,
      url: "http://127.0.0.1:3101",
      reuseExistingServer: !ci,
      timeout: 120_000,
      env: {
        NEXT_TELEMETRY_DISABLED: "1",
      },
    },
  ],
});
