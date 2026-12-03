import { expect, test } from "@playwright/test";
import { StatusPage } from "./pages/status-page";

test.describe("status view without results", () => {
  test("shows both empty states and the regeneration commands", async ({
    page,
  }) => {
    const status = new StatusPage(page);
    await status.goto();

    await expect(status.heading()).toBeVisible();
    await expect(status.overallStatus("unknown")).toBeVisible();

    await expect(status.emptyMessage("No reliability results yet")).toBeVisible();
    await expect(status.emptyMessage("No eval results yet")).toBeVisible();

    await expect(
      status.command(
        "uv run pytest -m reliability --reliability-results results/reliability/history.json",
      ),
    ).toBeVisible();
    await expect(
      status.command("uv run psx-eval --results results/eval/history.json"),
    ).toBeVisible();
  });
});
