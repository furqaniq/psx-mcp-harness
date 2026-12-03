import type { Metadata } from "next";
import { AppShell } from "../../components/app-shell";
import { AgentChat } from "../../components/agent-chat";

export const metadata: Metadata = {
  title: "PSX Agent — PSX MCP Harness",
  description:
    "Ask the PSX Agent about a quote, company financials, or sector. Tool calls and validated data are shown before every answer.",
};

export default function AgentPage() {
  return (
    <AppShell
      active="agent"
      topbarMeta={<span className="mono muted">session · in-memory</span>}
      sideStatus={{ tone: "neutral", label: "Server-side proxy" }}
      sideMeta="transcript · in-memory only"
    >
      <AgentChat />
    </AppShell>
  );
}
