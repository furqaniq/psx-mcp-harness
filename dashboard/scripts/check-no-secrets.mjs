import { existsSync, readdirSync, readFileSync } from "node:fs";
import path from "node:path";

const dashboardDir = path.resolve(import.meta.dirname, "..");
const sourceDirs = ["app", "components", "lib"];
const sourceExtensions = new Set([".ts", ".tsx", ".js", ".jsx", ".mjs", ".css"]);
const buildExtensions = new Set([
  ".js",
  ".mjs",
  ".css",
  ".html",
  ".json",
  ".txt",
  ".map",
]);
const forbidden = [
  ["NEXT_PUBLIC_", /NEXT_PUBLIC_/],
  ["GEMINI_API_KEY", /GEMINI_API_KEY/],
  ["PSX_MCP_AUTH_TOKEN", /PSX_MCP_AUTH_TOKEN/],
  ["API_KEY", /\bAPI_KEY\b/],
  ["SECRET", /\bSECRET\b/],
  ["TOKEN", /\bTOKEN\b/],
];
const builtForbidden = [
  ["GEMINI_API_KEY", /GEMINI_API_KEY/],
  ["PSX_MCP_AUTH_TOKEN", /PSX_MCP_AUTH_TOKEN/],
  ["a Google API key literal", /AIza[0-9A-Za-z_-]{30,}/],
  ["a private key block", /-----BEGIN [A-Z ]*PRIVATE KEY-----/],
];

function walk(directory) {
  const files = [];
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const fullPath = path.join(directory, entry.name);
    if (entry.isDirectory()) {
      files.push(...walk(fullPath));
      continue;
    }
    if (entry.isFile() && sourceExtensions.has(path.extname(entry.name))) {
      files.push(fullPath);
    }
  }
  return files;
}

function walkBuild(directory) {
  const files = [];
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const fullPath = path.join(directory, entry.name);
    if (entry.isDirectory()) {
      files.push(...walkBuild(fullPath));
      continue;
    }
    if (entry.isFile() && buildExtensions.has(path.extname(entry.name))) {
      files.push(fullPath);
    }
  }
  return files;
}

function isServerOnlyModule(contents) {
  const head = contents.split("\n").slice(0, 8).join("\n");
  return (
    /^\s*import\s+["']server-only["'];?\s*$/m.test(head) &&
    !/^\s*["']use client["'];?\s*$/m.test(head)
  );
}

const findings = [];

for (const directory of sourceDirs) {
  const fullDirectory = path.join(dashboardDir, directory);
  if (!existsSync(fullDirectory)) {
    continue;
  }
  for (const file of walk(fullDirectory)) {
    const relative = path.relative(dashboardDir, file);
    const contents = readFileSync(file, "utf8");
    if (isServerOnlyModule(contents)) {
      // Explicit server-only modules may name their own environment keys;
      // Next.js refuses to bundle them into a Client Component.
      continue;
    }
    const lines = contents.split("\n");
    lines.forEach((line, index) => {
      const scannable = line.replaceAll("DASHBOARD_RESULTS_DIR", "");
      for (const [name, pattern] of forbidden) {
        if (pattern.test(scannable)) {
          findings.push(`${relative}:${index + 1}: ${name}`);
        }
      }
    });
  }
}

const staticDir = path.join(dashboardDir, ".next", "static");
if (existsSync(staticDir)) {
  for (const file of walkBuild(staticDir)) {
    const relative = path.relative(dashboardDir, file);
    const contents = readFileSync(file, "utf8");
    for (const [name, pattern] of builtForbidden) {
      if (pattern.test(contents)) {
        findings.push(`${relative}: built client bundle contains ${name}`);
      }
    }
  }
}

if (findings.length > 0) {
  console.error("Forbidden secret-bearing identifiers found:");
  for (const finding of findings) {
    console.error(`  ${finding}`);
  }
  process.exit(1);
}

const builtMessage = existsSync(staticDir)
  ? " and the built .next/static bundle"
  : " (built .next/static bundle not present; build before release to scan it)";
console.log(
  `No secret-bearing identifiers found in ${sourceDirs.map((dir) => `${dir}/`).join(", ")}${builtMessage}.`,
);
