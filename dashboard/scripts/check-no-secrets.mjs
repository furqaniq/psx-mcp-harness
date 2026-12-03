import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";

const dashboardDir = path.resolve(import.meta.dirname, "..");
const sourceDirs = ["app", "components", "lib"];
const extensions = new Set([".ts", ".tsx", ".js", ".jsx", ".mjs", ".css"]);
const forbidden = [
  ["NEXT_PUBLIC_", /NEXT_PUBLIC_/],
  ["GEMINI_API_KEY", /GEMINI_API_KEY/],
  ["API_KEY", /\bAPI_KEY\b/],
  ["SECRET", /\bSECRET\b/],
  ["TOKEN", /\bTOKEN\b/],
];

function walk(directory) {
  const files = [];
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const fullPath = path.join(directory, entry.name);
    if (entry.isDirectory()) {
      files.push(...walk(fullPath));
      continue;
    }
    if (entry.isFile() && extensions.has(path.extname(entry.name))) {
      files.push(fullPath);
    }
  }
  return files;
}

const findings = [];

for (const directory of sourceDirs) {
  const fullDirectory = path.join(dashboardDir, directory);
  for (const file of walk(fullDirectory)) {
    const relative = path.relative(dashboardDir, file);
    const lines = readFileSync(file, "utf8").split("\n");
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

if (findings.length > 0) {
  console.error("Forbidden secret-bearing identifiers found:");
  for (const finding of findings) {
    console.error(`  ${finding}`);
  }
  process.exit(1);
}

console.log(
  `No secret-bearing identifiers found in ${sourceDirs.map((dir) => `${dir}/`).join(", ")}.`,
);
