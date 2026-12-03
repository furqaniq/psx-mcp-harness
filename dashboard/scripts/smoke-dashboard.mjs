import { spawn } from "node:child_process";
import { once } from "node:events";
import net from "node:net";
import path from "node:path";

const dashboardDir = path.resolve(import.meta.dirname, "..");
const nextBin = path.join(dashboardDir, "node_modules", "next", "dist", "bin", "next");

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function findFreePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.on("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      const port = typeof address === "object" && address ? address.port : 0;
      server.close(() => resolve(port));
    });
  });
}

async function resolvePort() {
  const configured = process.env.DASHBOARD_PORT;
  if (configured === undefined || configured === "") {
    return findFreePort();
  }
  const port = Number(configured);
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    throw new Error(`DASHBOARD_PORT must be a port number, received "${configured}".`);
  }
  return port;
}

async function waitForPage(url, child, getLogs, getSpawnError) {
  const deadline = Date.now() + 20000;
  let lastError = null;

  while (Date.now() < deadline) {
    const spawnError = getSpawnError();
    if (spawnError) {
      throw new Error(`Could not start next start: ${spawnError.message}`);
    }
    if (child.exitCode !== null) {
      throw new Error(
        `next start exited with code ${child.exitCode}.\n${getLogs()}`,
      );
    }

    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(2000) });
      if (response.status === 200) {
        return response;
      }
      lastError = new Error(`HTTP ${response.status}`);
    } catch (error) {
      lastError = error;
    }
    await delay(250);
  }

  throw new Error(
    `Dashboard did not answer at ${url} within 20 seconds: ${lastError?.message ?? "unknown error"}\n${getLogs()}`,
  );
}

const port = await resolvePort();
const baseUrl = `http://127.0.0.1:${port}`;
const url = `${baseUrl}/`;
const child = spawn(process.execPath, [nextBin, "start", "-p", String(port)], {
  cwd: dashboardDir,
  env: { ...process.env, NEXT_TELEMETRY_DISABLED: "1" },
  stdio: ["ignore", "pipe", "pipe"],
});

let output = "";
let spawnError = null;
child.stdout.on("data", (chunk) => {
  output += chunk.toString();
});
child.stderr.on("data", (chunk) => {
  output += chunk.toString();
});
child.on("error", (error) => {
  spawnError = error;
});

try {
  const response = await waitForPage(
    url,
    child,
    () => output,
    () => spawnError,
  );
  const body = await response.text();
  const text = body
    .replace(/<!--[\s\S]*?-->/g, "")
    .replace(/<[^>]+>/g, " ");

  const checks = [
    ["Reliability", text.includes("Reliability")],
    ["Tool-use eval", text.includes("Tool-use eval")],
  ];
  const hasPassCount = /\b\d+\s+passed\s+·\s+\d+\s+failed/.test(text);
  const hasEmptyState = text.includes("No reliability results yet");
  checks.push([
    "a reliability pass count or the empty state",
    hasPassCount || hasEmptyState,
  ]);

  const agentResponse = await waitForPage(
    `${baseUrl}/agent`,
    child,
    () => output,
    () => spawnError,
  );
  const agentBody = await agentResponse.text();
  const agentText = agentBody
    .replace(/<!--[\s\S]*?-->/g, "")
    .replace(/<[^>]+>/g, " ");
  checks.push([
    "the agent empty state",
    agentText.includes("Ask the market.") &&
      agentText.includes("Ask about a price"),
  ]);

  const failed = checks.filter(([, passed]) => !passed).map(([label]) => label);
  if (failed.length > 0) {
    throw new Error(
      `Dashboard response was missing: ${failed.join(", ")}.\n${body.slice(0, 2000)}`,
    );
  }

  console.log(
    `dashboard smoke passed: ${url} and ${baseUrl}/agent (HTTP 200)`,
  );
} finally {
  if (child.exitCode === null && !spawnError) {
    child.kill("SIGTERM");
    const exited = await Promise.race([
      once(child, "exit").then(() => true),
      delay(5000).then(() => false),
    ]);
    if (!exited && child.exitCode === null) {
      child.kill("SIGKILL");
    }
  }
}
