import { expect, test } from "@playwright/test";
import type { Route } from "@playwright/test";
import {
  cementSuccess,
  hblSuccess,
  unknownSymbolFailure,
} from "./fixtures/agent-responses";
import { AgentPage } from "./pages/agent-page";

function fulfillJson(route: Route, status: number, body: unknown) {
  return route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}

test.describe("PSX Agent conversation", () => {
  test("shows the user turn and working state, then trace, validated data and answer in order", async ({
    page,
  }) => {
    const agent = new AgentPage(page);
    let release!: () => void;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });

    await page.route("**/api/agent", async (route) => {
      await gate;
      await fulfillJson(route, 200, hblSuccess);
    });

    await agent.goto();
    const requestSent = page.waitForRequest("**/api/agent");
    await agent.ask("What is the P/E ratio for HBL?");
    await requestSent;

    // While the route is held open the transcript shows the question and the
    // pending indicator, and Clear cannot discard an in-flight turn.
    await expect(agent.yourTurns()).toHaveCount(1);
    await expect(agent.working()).toBeVisible();
    await expect(agent.clearButton()).toBeDisabled();
    await expect(agent.agentTurns()).toHaveCount(1);

    release();

    await expect(agent.working()).toHaveCount(0);
    await expect(agent.agentTurns()).toHaveCount(1);

    const toolCall = agent.toolCalls().first();
    await expect(toolCall).toContainText("get_company_financials");
    await expect(toolCall).toContainText('{"symbol":"HBL"}');
    await expect(toolCall).toContainText("418 ms · hit");

    const validated = agent.validatedData().first();
    await expect(validated).toContainText("P/E (TTM)");
    await expect(validated).toContainText("6.47");

    const answer = agent.answers().first();
    await expect(answer).toContainText("6.47");

    // The contract requires tool trace, then validated data, then answer.
    const groupOrder = await agent.latestTurnGroupOrder();
    expect(groupOrder).toEqual(["Tool call", "Validated data", "Answer"]);

    const userBox = await agent.yourTurns().first().boundingBox();
    const toolBox = await toolCall.boundingBox();
    const validatedBox = await validated.boundingBox();
    const answerBox = await answer.boundingBox();
    expect(userBox).not.toBeNull();
    expect(toolBox).not.toBeNull();
    expect(validatedBox).not.toBeNull();
    expect(answerBox).not.toBeNull();
    expect(userBox!.y).toBeLessThan(toolBox!.y);
    expect(toolBox!.y).toBeLessThan(validatedBox!.y);
    expect(validatedBox!.y).toBeLessThan(answerBox!.y);
  });

  test("a second question appends another turn and keeps the first", async ({
    page,
  }) => {
    const agent = new AgentPage(page);
    const apiBodies: string[] = [];
    let call = 0;

    page.on("request", (request) => {
      if (request.url().endsWith("/api/agent")) {
        apiBodies.push(request.postData() ?? "");
      }
    });

    await page.route("**/api/agent", async (route) => {
      const body = call === 0 ? hblSuccess : cementSuccess;
      call += 1;
      await fulfillJson(route, 200, body);
    });

    await agent.goto();
    await agent.ask("What is the P/E ratio for HBL?");
    await expect(agent.agentTurns()).toHaveCount(1);
    await expect(agent.answers()).toHaveCount(1);

    await agent.ask("How is the cement sector performing today?");
    await expect(agent.agentTurns()).toHaveCount(2);
    await expect(agent.answers()).toHaveCount(2);

    await expect(
      agent.yourTurns().filter({ hasText: "What is the P/E ratio for HBL?" }),
    ).toBeVisible();
    await expect(
      agent
        .yourTurns()
        .filter({ hasText: "How is the cement sector performing today?" }),
    ).toBeVisible();

    await expect(agent.toolCalls()).toHaveCount(2);
    await expect(agent.toolCalls().nth(1)).toContainText(
      "get_sector_performance",
    );

    // The second request carries the first turn as text history.
    expect(apiBodies).toHaveLength(2);
    expect(apiBodies[1]).toContain("What is the P/E ratio for HBL?");
    expect(apiBodies[1]).toContain("history");
  });

  test("Clear resets the transcript without reloading the page", async ({
    page,
  }) => {
    const agent = new AgentPage(page);
    await page.route("**/api/agent", (route) =>
      fulfillJson(route, 200, hblSuccess),
    );

    await agent.goto();
    await agent.ask("What is the P/E ratio for HBL?");
    await expect(agent.answers()).toHaveCount(1);

    const urlBefore = page.url();
    await page.evaluate(() => {
      (window as unknown as { __e2eMarker?: string }).__e2eMarker =
        "still-here";
    });

    await agent.clear();

    await expect(agent.yourTurns()).toHaveCount(0);
    await expect(agent.agentTurns()).toHaveCount(0);
    await expect(agent.emptyState()).toBeVisible();
    await expect(agent.input()).toHaveValue("");

    expect(page.url()).toBe(urlBefore);
    const marker = await page.evaluate(
      () => (window as unknown as { __e2eMarker?: string }).__e2eMarker,
    );
    expect(marker).toBe("still-here");
  });

  test("a typed server failure renders an Agent failure status and no answer", async ({
    page,
  }) => {
    const agent = new AgentPage(page);
    await page.route("**/api/agent", (route) =>
      fulfillJson(route, 502, unknownSymbolFailure),
    );

    await agent.goto();
    await agent.ask("What is the price of NOPE?");

    const failure = agent.failure();
    await expect(failure).toBeVisible();
    await expect(failure).toContainText("unknown_symbol");
    await expect(failure).toContainText("Unknown symbol NOPE");

    await expect(agent.failedToolCalls()).toHaveCount(1);
    await expect(agent.failedToolCalls().first()).toContainText("get_quote");
    await expect(agent.answers()).toHaveCount(0);
  });
});
