#!/usr/bin/env node
/**
 * Prepare two isolated production builds for the Playwright suite.
 *
 * Next.js rewrites `next-env.d.ts` and `tsconfig.json` when `distDir` changes,
 * so E2E never points the real dashboard at a custom dist directory. Instead it
 * copies the dashboard source to OS temp dirs, symlinks the installed
 * `node_modules`, and runs a standard `next build` in each copy.
 *
 * Main build  -> committed E2E fixtures (deterministic status page).
 * Empty build -> an empty results directory (missing-results empty state).
 */

import { spawnSync } from "node:child_process";
import {
  cpSync,
  existsSync,
  mkdirSync,
  rmSync,
  symlinkSync,
} from "node:fs";
import os from "node:os";
import path from "node:path";

const dashboardDir = path.resolve(import.meta.dirname, "..");
const nextBin = path.join(
  dashboardDir,
  "node_modules",
  "next",
  "dist",
  "bin",
  "next",
);
const nodeModules = path.join(dashboardDir, "node_modules");
const fixturesResultsDir = path.join(
  dashboardDir,
  "e2e",
  "fixtures",
  "results",
);

const EXCLUDED_TOP_LEVEL = new Set([
  "node_modules",
  ".next",
  "e2e",
  "playwright-report",
  "test-results",
  "scripts",
  "tsconfig.tsbuildinfo",
]);

const targets = [
  {
    label: "main",
    dir: path.join(os.tmpdir(), "psx-mcp-e2e-main"),
    resultsDir: fixturesResultsDir,
    cleanResults: false,
  },
  {
    label: "empty",
    dir: path.join(os.tmpdir(), "psx-mcp-e2e-empty"),
    resultsDir: path.join(os.tmpdir(), "psx-mcp-e2e-empty-results"),
    cleanResults: true,
  },
];

function copyDashboard(destination) {
  cpSync(dashboardDir, destination, {
    recursive: true,
    filter(source) {
      if (source === dashboardDir) {
        return true;
      }
      const relative = path.relative(dashboardDir, source);
      const topLevel = relative.split(path.sep)[0];
      if (EXCLUDED_TOP_LEVEL.has(topLevel)) {
        return false;
      }
      if (topLevel.startsWith(".next-")) {
        return false;
      }
      // Never copy a developer's local env file into a throwaway build. The
      // Playwright webServer env supplies only dummy placeholders.
      if (
        topLevel === ".env" ||
        (topLevel.startsWith(".env.") && topLevel !== ".env.example")
      ) {
        return false;
      }
      return true;
    },
  });
  symlinkSync(
    nodeModules,
    path.join(destination, "node_modules"),
    process.platform === "win32" ? "junction" : "dir",
  );
}

function build(destination, resultsDir) {
  // Turbopack refuses to resolve `next` through a `node_modules` symlink that
  // points outside its workspace root. The bundled webpack builder follows the
  // symlink and still produces a standard `.next` production build.
  const result = spawnSync(process.execPath, [nextBin, "build", "--webpack"], {
    cwd: destination,
    stdio: "inherit",
    env: {
      ...process.env,
      NEXT_TELEMETRY_DISABLED: "1",
      DASHBOARD_RESULTS_DIR: resultsDir,
    },
  });
  if (result.error) {
    throw result.error;
  }
  if (result.status !== 0) {
    throw new Error(
      `next build failed (exit ${result.status ?? result.signal ?? "unknown"}) in ${destination}`,
    );
  }
}

for (const target of targets) {
  console.log(`\n[e2e] Preparing ${target.label} build in ${target.dir}`);
  rmSync(target.dir, { recursive: true, force: true });
  mkdirSync(target.dir, { recursive: true });

  if (target.cleanResults) {
    rmSync(target.resultsDir, { recursive: true, force: true });
  }
  if (!existsSync(target.resultsDir)) {
    mkdirSync(target.resultsDir, { recursive: true });
  }

  copyDashboard(target.dir);
  build(target.dir, target.resultsDir);
  console.log(`[e2e] ${target.label} build ready (${target.resultsDir})`);
}

console.log("\n[e2e] Both production builds are ready.");
