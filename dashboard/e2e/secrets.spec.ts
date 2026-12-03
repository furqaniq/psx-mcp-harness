import { expect, test } from "@playwright/test";

// The servers are started with these literal placeholders, never real values.
const PLACEHOLDERS = [
  "e2e-placeholder-gemini-key",
  "e2e-placeholder-mcp-token",
];

const API_KEY_LITERAL = /AIza[0-9A-Za-z_-]{30,}/;
const PRIVATE_KEY_BLOCK = /-----BEGIN [A-Z ]*PRIVATE KEY-----/;

test.describe("no secrets reach the browser", () => {
  test("status and agent pages only serve public traffic", async ({
    page,
  }) => {
    const requestUrls: string[] = [];
    const requestHeaders: Array<Record<string, string>> = [];
    const responseHeaders: string[] = [];
    const responseBodies: string[] = [];
    const pending: Array<Promise<void>> = [];

    page.on("request", (request) => {
      requestUrls.push(request.url());
      pending.push(
        request
          .allHeaders()
          .then((headers) => {
            requestHeaders.push(headers);
          })
          .catch(() => undefined),
      );
    });

    page.on("response", (response) => {
      responseHeaders.push(
        `${response.url()}\n${JSON.stringify(response.headers())}`,
      );
      const contentType = response.headers()["content-type"] ?? "";
      if (!/text|json|javascript|ecmascript/i.test(contentType)) {
        return;
      }
      pending.push(
        response
          .text()
          .then((body) => {
            responseBodies.push(`${response.url()}\n${body}`);
          })
          .catch(() => undefined),
      );
    });

    await page.goto("/");
    await page.goto("/agent");
    await page.waitForLoadState("networkidle");
    await Promise.all(pending);

    const traffic = [
      requestUrls.join("\n"),
      requestHeaders.map((headers) => JSON.stringify(headers)).join("\n"),
      responseHeaders.join("\n"),
      responseBodies.join("\n"),
      await page.content(),
    ].join("\n");

    for (const placeholder of PLACEHOLDERS) {
      expect(traffic).not.toContain(placeholder);
    }
    expect(traffic).not.toMatch(API_KEY_LITERAL);
    expect(traffic).not.toMatch(PRIVATE_KEY_BLOCK);

    for (const headers of requestHeaders) {
      const names = Object.keys(headers).map((name) => name.toLowerCase());
      expect(names).not.toContain("authorization");
    }
  });

  test("the proxy fails offline without echoing credentials", async ({
    request,
  }) => {
    const response = await request.post("/api/agent", {
      data: { question: "What is HBL?" },
    });

    expect(response.status()).toBe(502);
    const body = await response.text();
    const headers = JSON.stringify(response.headers());
    const parsed = JSON.parse(body) as {
      ok: boolean;
      error?: { kind?: string; message?: string };
    };
    expect(parsed.ok).toBe(false);
    expect(parsed.error?.kind).toBe("mcp_error");
    expect(body).not.toContain(PLACEHOLDERS[0]);
    expect(body).not.toContain(PLACEHOLDERS[1]);
    expect(body).not.toMatch(API_KEY_LITERAL);
    expect(body).not.toMatch(PRIVATE_KEY_BLOCK);
    expect(headers).not.toContain(PLACEHOLDERS[0]);
    expect(headers).not.toContain(PLACEHOLDERS[1]);
  });
});
