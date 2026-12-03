import type { Locator, Page } from "@playwright/test";

/** Role- and label-based access to the status view. */
export class StatusPage {
  readonly page: Page;

  constructor(page: Page) {
    this.page = page;
  }

  async goto(): Promise<void> {
    await this.page.goto("/");
  }

  heading(): Locator {
    return this.page.getByRole("heading", {
      level: 1,
      name: "How we know it works.",
    });
  }

  overallStatus(label: "healthy" | "degraded" | "unknown"): Locator {
    return this.page.getByLabel(`Overall status: ${label}`);
  }

  reliabilitySection(): Locator {
    return this.page.getByRole("region", { name: "Reliability" });
  }

  evalSection(): Locator {
    return this.page.getByRole("region", { name: "Tool-use eval" });
  }

  reliabilitySummary(text: string): Locator {
    return this.reliabilitySection().getByText(text, { exact: true });
  }

  evalSummary(text: string): Locator {
    return this.evalSection().getByText(text, { exact: true });
  }

  emptyMessage(text: string): Locator {
    return this.page.getByRole("status").filter({ hasText: text });
  }

  command(text: string): Locator {
    return this.page.getByText(text, { exact: true });
  }

  async openPromptResults(): Promise<void> {
    await this.evalSection()
      .getByText("Prompt results", { exact: true })
      .click();
  }

  evalCell(text: string | RegExp): Locator {
    return this.evalSection().getByText(text, { exact: false });
  }
}
