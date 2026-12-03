import { expect, test } from "@playwright/test";
import { StatusPage } from "./pages/status-page";

test.describe("status view", () => {
  test("renders the committed fixture histories and their failures", async ({
    page,
  }) => {
    const status = new StatusPage(page);
    await status.goto();

    await expect(status.heading()).toBeVisible();
    await expect(status.overallStatus("degraded")).toBeVisible();

    await expect(status.reliabilitySummary("17 passed · 0 failed")).toBeVisible();
    await expect(status.evalSummary("9 passed · 1 failed")).toBeVisible();

    await status.openPromptResults();
    await expect(status.evalCell("quote.mcb")).toBeVisible();
    await expect(status.evalCell("wrong_tool")).toBeVisible();
  });
});
