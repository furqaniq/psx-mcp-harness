import type { Locator, Page } from "@playwright/test";

/** Role- and label-based access to the PSX Agent conversation. */
export class AgentPage {
  readonly page: Page;

  constructor(page: Page) {
    this.page = page;
  }

  async goto(): Promise<void> {
    await this.page.goto("/agent");
  }

  transcript(): Locator {
    return this.page.getByRole("log", { name: "Conversation transcript" });
  }

  input(): Locator {
    return this.page.getByRole("textbox", { name: "Your question" });
  }

  sendButton(): Locator {
    return this.page.getByRole("button", { name: "Send" });
  }

  clearButton(): Locator {
    return this.page.getByRole("button", { name: "Clear" });
  }

  async ask(question: string): Promise<void> {
    await this.input().fill(question);
    await this.sendButton().click();
  }

  async clear(): Promise<void> {
    await this.clearButton().click();
  }

  yourTurns(): Locator {
    return this.transcript().getByRole("group", {
      name: "Your turn",
      exact: true,
    });
  }

  agentTurns(): Locator {
    return this.transcript().getByRole("group", {
      name: "Agent turn",
      exact: true,
    });
  }

  toolCalls(): Locator {
    return this.transcript().getByRole("group", {
      name: "Tool call",
      exact: true,
    });
  }

  failedToolCalls(): Locator {
    return this.transcript().getByRole("group", {
      name: "Failed tool call",
      exact: true,
    });
  }

  validatedData(): Locator {
    return this.transcript().getByRole("group", {
      name: "Validated data",
      exact: true,
    });
  }

  answers(): Locator {
    return this.transcript().getByRole("group", {
      name: "Answer",
      exact: true,
    });
  }

  working(): Locator {
    return this.transcript().getByRole("status", {
      name: "Agent working",
      exact: true,
    });
  }

  failure(): Locator {
    return this.transcript().getByRole("status", {
      name: "Agent failure",
      exact: true,
    });
  }

  emptyState(): Locator {
    return this.transcript().getByText("Ask about a price", {
      exact: false,
    });
  }

  /** Direct child group labels of the latest agent turn, in DOM order. */
  async latestTurnGroupOrder(): Promise<string[]> {
    const latest = this.agentTurns().last();
    return latest.evaluate((element) =>
      Array.from(element.children)
        .map((child) => child.getAttribute("aria-label"))
        .filter((label): label is string => Boolean(label)),
    );
  }
}
