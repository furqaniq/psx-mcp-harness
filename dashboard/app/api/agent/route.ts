import { loadAgentConfig } from "../../../lib/agent-config";
import { handleAgentRequest } from "../../../lib/agent-route";
import { runAgent } from "../../../lib/agent-runner";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
export const maxDuration = 60;

export async function POST(request: Request): Promise<Response> {
  return handleAgentRequest(request, {
    loadConfig: loadAgentConfig,
    runAgent,
  });
}
