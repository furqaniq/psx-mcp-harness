import "server-only";

/**
 * Real MCP and Gemini adapters for the agent loop.
 *
 * Both are created per request. The MCP client is closed by the runner's
 * `finally` block; the Gemini API key and MCP token stay in this server module.
 */

import { GoogleGenAI } from "@google/genai";
import type {
  Content,
  FunctionDeclaration,
  GenerateContentConfig,
} from "@google/genai";
import { FunctionCallingConfigMode } from "@google/genai";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";

import type { AgentConfig } from "./agent-contract";
import { isRecord } from "./agent-contract";
import type {
  AgentMcpGateway,
  AgentModelCall,
  AgentModelGateway,
  AgentModelTurn,
  AgentToolSchema,
} from "./agent-loop";
import { AgentGatewayError } from "./agent-loop";

export interface ConnectedMcp extends AgentMcpGateway {
  close(): Promise<void>;
}

export async function connectAgentMcp(
  config: AgentConfig,
  signal?: AbortSignal,
): Promise<ConnectedMcp> {
  const headers: Record<string, string> = {};
  if (config.mcpAuthToken) {
    headers.Authorization = `Bearer ${config.mcpAuthToken}`;
  }

  const transport = new StreamableHTTPClientTransport(new URL(config.mcpUrl), {
    requestInit: {
      ...(Object.keys(headers).length > 0 ? { headers } : {}),
      ...(signal ? { signal } : {}),
    },
  });
  const client = new Client(
    { name: "psx-agent-dashboard", version: "1.0.0" },
    { capabilities: {} },
  );

  try {
    await client.connect(transport);
  } catch (error) {
    await client.close().catch(() => undefined);
    throw error;
  }

  return {
    async listTools(): Promise<AgentToolSchema[]> {
      const { tools } = await client.listTools(undefined, {
        timeout: config.timeoutMs,
      });
      return tools.map((tool) => ({
        name: tool.name,
        ...(tool.description ? { description: tool.description } : {}),
        inputSchema: tool.inputSchema as Record<string, unknown>,
      }));
    },
    async callTool(name, args): Promise<unknown> {
      const result = await client.callTool(
        { name, arguments: args },
        undefined,
        { timeout: config.timeoutMs },
      );
      return extractToolPayload(result);
    },
    async close(): Promise<void> {
      await client.close().catch(() => undefined);
    },
  };
}

export function createGeminiModel(
  config: AgentConfig,
  signal?: AbortSignal,
): AgentModelGateway {
  const ai = new GoogleGenAI({
    apiKey: config.apiKey,
    httpOptions: {
      apiVersion: "v1beta",
      timeout: config.timeoutMs,
      retryOptions: { attempts: 1 },
    },
  });

  return {
    async generate(call: AgentModelCall): Promise<AgentModelTurn> {
      const declarations: FunctionDeclaration[] = call.tools.map((tool) => ({
        name: tool.name,
        ...(tool.description ? { description: tool.description } : {}),
        parametersJsonSchema: tool.inputSchema,
      }));

      const requestConfig: GenerateContentConfig = {
        temperature: 0,
        ...(signal ? { abortSignal: signal } : {}),
        tools: [{ functionDeclarations: declarations }],
        toolConfig: {
          functionCallingConfig: {
            mode: call.forceToolCall
              ? FunctionCallingConfigMode.ANY
              : FunctionCallingConfigMode.AUTO,
          },
        },
      };

      let response: Awaited<
        ReturnType<typeof ai.models.generateContent>
      >;
      try {
        response = await ai.models.generateContent({
          model: call.model,
          contents: call.contents as Content[],
          config: requestConfig,
        });
      } catch (error) {
        throw modelError(error);
      }

      const content = response.candidates?.[0]?.content;
      if (!content) {
        throw new AgentGatewayError(
          "model_error",
          "Gemini returned no candidate content.",
        );
      }

      return {
        content,
        text: response.text ?? "",
        calls: extractFunctionCalls(content),
      };
    },
  };
}

function extractFunctionCalls(content: Content): Array<{
  name: string;
  args: Record<string, unknown>;
}> {
  const calls: Array<{ name: string; args: Record<string, unknown> }> = [];
  for (const part of content.parts ?? []) {
    const functionCall = part.functionCall;
    if (!functionCall?.name) {
      continue;
    }
    calls.push({
      name: functionCall.name,
      args: isRecord(functionCall.args) ? functionCall.args : {},
    });
  }
  return calls;
}

function extractToolPayload(result: unknown): unknown {
  if (!isRecord(result)) {
    return result;
  }
  if (isRecord(result.structuredContent)) {
    return result.structuredContent;
  }
  const content = Array.isArray(result.content) ? result.content : [];
  for (const item of content) {
    if (
      isRecord(item) &&
      item.type === "text" &&
      typeof item.text === "string"
    ) {
      return item.text;
    }
  }
  return result;
}

function modelError(error: unknown): AgentGatewayError {
  if (error instanceof AgentGatewayError) {
    return error;
  }
  const status = (error as { status?: unknown } | null)?.status;
  const message = error instanceof Error ? error.message : String(error);
  if (status === 429 || /\b429\b|RESOURCE_EXHAUSTED|rate limit/i.test(message)) {
    return new AgentGatewayError(
      "rate_limited",
      `Gemini rate limit reached: ${message.slice(0, 2_000)}`,
    );
  }
  return new AgentGatewayError(
    "model_error",
    `Gemini call failed: ${message.slice(0, 2_000)}`,
  );
}
