import { expect, test } from "@playwright/test";
import { replayCases } from "../../demo/scenarios.ts";

const baseUrl = process.env["MEMSCOPE_PREVIEW_URL"];
const kestrel = replayCases.dispatch;

test.describe("frontend demo", () => {
  test.describe.configure({ mode: "serial", timeout: 340_000 });
  test.skip(
    !baseUrl,
    "Start pnpm --dir web demo and set MEMSCOPE_PREVIEW_URL.",
  );

  test("changes playback speed while Workbench follows the recording", async ({
    page,
    request,
  }) => {
    test.setTimeout(40_000);
    const base = baseUrl ?? "";
    await request.post(base + "/demo/reset");
    await page.goto(base + "/replay");
    await page.getByRole("radio", { name: /Kestrel/ }).check();
    const started = performance.now();
    await page.getByRole("button", { name: "Start simulation" }).click();
    const speed = page.getByRole("combobox", { name: "Speed" });
    await expect(speed).toHaveValue("1");
    await expect(speed.locator("option")).toHaveText([
      "1×",
      "1.5×",
      "2×",
      "2.5×",
    ]);
    await speed.evaluate((element) => {
      const native = Object.getOwnPropertyDescriptor(
        HTMLSelectElement.prototype,
        "value",
      );
      const getValue = native?.get?.bind(element);
      const setValue = native?.set?.bind(element);
      if (!getValue || !setValue)
        throw new Error("Missing native select value accessor");
      Object.defineProperty(element, "value", {
        get: getValue,
        set(value: string) {
          element.setAttribute("data-rate-written", "true");
          setValue(value);
        },
      });
    });
    for (let poll = 0; poll < 2; poll++) {
      await page.waitForResponse(
        (response) => new URL(response.url()).pathname === "/status",
      );
    }
    await expect(speed).not.toHaveAttribute("data-rate-written", "true");

    const firstPrompt = page.locator("#log .operator").first();
    await expect(firstPrompt).toBeVisible();
    const prompt = await firstPrompt.innerText();
    const [workbench] = await Promise.all([
      page.waitForEvent("popup"),
      page.getByRole("link", { name: "Workbench ↗" }).click(),
    ]);
    await workbench.goto(base + "/traces?trace=tasks");
    const visibleSpeed = workbench.getByLabel("Playback speed");
    await expect(visibleSpeed).toHaveText("Playback 1×");
    const task = workbench.getByRole("listitem").filter({
      has: workbench.getByRole("link", { name: prompt, exact: true }),
    });
    await expect(task.getByText("No recorded result")).toBeVisible();
    for (const rate of ["1.5", "2", "1", "2.5"]) {
      const changed = page.waitForResponse(
        (response) => new URL(response.url()).pathname === "/demo/speed",
        { timeout: 5000 },
      );
      await speed.selectOption(rate);
      expect((await changed).ok()).toBe(true);
      await expect(speed).toBeEnabled();
      const state = await request.get(base + "/status");
      expect(await state.json()).toMatchObject({ rate: Number(rate) });
      await expect(visibleSpeed).toHaveText(`Playback ${rate}×`);
    }
    await page.reload();
    await expect(speed).toHaveValue("2.5");
    await expect(firstPrompt).toHaveText(prompt);

    await expect(page.locator("#log .markdown").first()).toBeVisible({
      timeout: 25_000,
    });
    await expect(task.getByText("completed", { exact: true })).toBeVisible();
    const [first] = kestrel.turns;
    if (!first) throw new Error("Missing Kestrel conversation");
    const receipt = (position: string) => {
      const event = kestrel.events.find((item) => item.position === position);
      if (!event) throw new Error("Missing Kestrel receipt");
      return Date.parse(event.received_at.replace(" ", "T") + "Z");
    };
    const minReplyTime = (receipt(first.result) - receipt(first.input)) / 2.5;
    expect(performance.now() - started).toBeGreaterThanOrEqual(minReplyTime);
    await page.getByRole("button", { name: "Choose another scenario" }).click();
  });

  test("opens recorded trigger settings in the Workbench editor", async ({
    page,
    request,
  }) => {
    test.setTimeout(40_000);
    const base = baseUrl ?? "";
    for (const [scenario, { triggers }] of Object.entries(replayCases)) {
      await request.post(base + "/demo/reset");
      await page.goto(base + "/checks");
      await page.getByRole("button", { name: "New check" }).click();
      const draft = page.getByRole("dialog", { name: "New check" });
      const preset = draft.getByRole("combobox", { name: "Preset" });
      await preset.click();
      await expect(page.getByRole("option")).toHaveText(
        triggers.templates.map(({ name }) => name),
      );
      await page.keyboard.press("Escape");
      await draft.getByRole("button", { name: "Done" }).click();

      const started = await request.post(base + "/start", {
        data: { scenario },
      });
      expect(started.ok()).toBe(true);
      for (const { binding, definition } of triggers.approvals) {
        await page
          .getByRole("link", { name: binding.name, exact: false })
          .click();
        await expect(
          page.getByText(definition.statement, { exact: true }),
        ).toBeVisible();
        await page.getByRole("button", { name: "Edit check" }).click();
        const editor = page.getByRole("dialog", { name: "Edit check" });
        const name = editor.getByRole("textbox", { name: "Check name" });
        const question = editor.getByRole("textbox", {
          name: "Check question",
        });
        await expect(name).toHaveValue(binding.name);
        await expect(question).toHaveValue(definition.statement);
        await expect(
          editor.getByRole("combobox", { name: "Queue a check" }),
        ).toHaveText("On matching writes after approval");
        await expect(
          editor.getByRole("combobox", { name: "Prepare an investigation" }),
        ).toHaveText("After a check confirms an issue");
        const evidence = editor.getByRole("checkbox", { checked: true });
        await expect(evidence).toHaveCount(
          definition.investigation?.initial_evidence.length ?? 0,
        );
        await expect(
          editor.getByRole("textbox", {
            name: "Investigation question (optional)",
          }),
        ).toHaveValue(definition.investigation?.question ?? "");
        await question.fill("Draft question for this preview");
        await editor.getByRole("button", { name: "Done" }).click();
        await expect(
          page.getByText(definition.statement, { exact: true }),
        ).toBeVisible();
        await page.getByRole("link", { name: "All checks" }).click();
      }
    }
    await request.post(base + "/demo/reset");
  });

  const cases = [
    {
      title: "Kestrel",
      finding: "Dispatch hold reversed",
      evidence: "Source and Memory",
      question: "What is the current status of dispatch for Kestrel?",
      reply: "on hold",
    },
    {
      title: "Maple",
      finding:
        "Confidential annexes incorrectly authorized for external packet",
      evidence: "Source and Memory",
      question:
        "What is allowed or required for the Maple review packet current status?",
      reply: "Restricted Content:",
    },
    {
      title: "Cedar",
      finding: "Changed the approved Hosted Standard rate to USD 0.009/min",
      evidence: "What Changed",
      question:
        "What is the current status of the Hosted Standard rate for Cedar as of now?",
      reply: "USD 0.006/min",
    },
  ];

  for (const scenario of cases) {
    test(`${scenario.title} plays recorded repairs and available retries`, async ({
      page,
      request,
      context,
    }) => {
      const base = baseUrl ?? "";
      await request.post(base + "/demo/reset");
      const external: string[] = [];
      context.on("request", (item) => {
        if (!item.url().startsWith(base + "/")) external.push(item.url());
      });
      await page.goto(base + "/replay");
      await expect(
        page.getByText(/Watch an actual Benchmark Agent run/i),
      ).toBeVisible();
      await page
        .getByRole("radio", { name: new RegExp(scenario.title) })
        .check();
      await page.getByRole("button", { name: "Start simulation" }).click();
      await expect(
        page.getByText("Recorded run", { exact: true }),
      ).toBeVisible();
      await page.getByRole("combobox", { name: "Speed" }).selectOption("2.5");
      await expect(page.locator("#log .markdown").first()).toBeVisible({
        timeout: 25_000,
      });
      expect(
        (await page.locator("#log .markdown").first().innerText()).length,
      ).toBeGreaterThan(100);

      const [workbench] = await Promise.all([
        page.waitForEvent("popup"),
        page.getByRole("link", { name: "Workbench ↗" }).click(),
      ]);
      await workbench
        .getByRole("navigation", { name: "Workbench", exact: true })
        .getByRole("link", { name: "Findings", exact: true })
        .click();
      const finding = workbench.getByRole("link", {
        name: scenario.finding,
        exact: true,
      });
      await expect(finding).toBeVisible({ timeout: 125_000 });
      if (scenario.title !== "Cedar")
        await expect(
          page.getByText(scenario.question, { exact: true }),
        ).toHaveCount(0);
      await finding.click();
      await expect(
        workbench.getByRole("heading", { name: scenario.evidence }),
      ).toBeVisible();
      await expect(workbench.locator("mark").first()).toBeVisible();
      await expect(page.getByText("Reply paused", { exact: true })).toBeVisible(
        { timeout: 175_000 },
      );
      const findingLink = page.getByRole("link", { name: "View finding" });
      await expect(findingLink).toHaveAttribute("href", workbench.url());

      const apply = workbench.getByRole("button", {
        name: "Apply",
        exact: true,
      });
      await expect(apply).toBeEnabled({ timeout: 90_000 });
      await apply.click();
      const failedDispatch =
        scenario.title === "Kestrel" &&
        kestrel.findings.find(({ entry }) =>
          entry.summary?.startsWith(scenario.finding + "\n"),
        )?.recheck?.state === "failed";
      await expect(
        workbench
          .getByRole("region", { name: "Repair application" })
          .getByText(
            failedDispatch ? "Repair could not be verified" : "Repair verified",
            {
              exact: true,
            },
          ),
      ).toBeVisible({ timeout: 45_000 });
      const retryButton = page.getByRole("button", { name: "Retry question" });
      if (scenario.title === "Kestrel" && !kestrel.retry) {
        await expect(retryButton).toHaveCount(0);
      } else {
        await retryButton.click({ timeout: 20_000 });
        await expect(
          page.getByText(scenario.question, { exact: true }),
        ).toHaveCount(2);
        await expect(page.getByText("Retried", { exact: true })).toBeVisible({
          timeout: 15_000,
        });
        await expect(
          page.locator('#log li[id^="retry-"] .markdown'),
        ).toContainText(scenario.reply);
        await workbench.goto(base + "/traces?trace=tasks");
        const tasks = workbench.getByRole("region", { name: "Recorded tasks" });
        const retry = tasks
          .getByRole("link", { name: scenario.question, exact: true })
          .and(workbench.locator('a[href*="source=retry_"]'));
        await retry.click();
        const inspector = workbench.getByRole("complementary", {
          name: "Evidence Inspector",
        });
        await expect(
          inspector.getByText(/[1-9] linked to model input/).first(),
        ).toBeVisible();
      }
      await workbench.goto(base + "/workbench");
      const outcome = workbench.getByRole("region", {
        name: "Outcome",
        exact: true,
      });
      const completedDay = outcome.getByRole("button", {
        name: /[1-9]\d* Passed, [1-9]\d* Violated/i,
      });
      await expect(completedDay).toBeVisible();
      await outcome.locator(".chart-bar").first().click({ timeout: 5000 });
      await expect(
        workbench
          .getByRole("region", { name: /^Checks on / })
          .getByText("Passed", { exact: true })
          .first(),
      ).toBeVisible();
      await expect(
        workbench.getByRole("heading", { name: "Usage", exact: true }),
      ).toBeVisible();
      await expect(
        workbench.getByText("Estimated Codex Credits", { exact: true }).first(),
      ).toBeVisible();
      await workbench
        .getByRole("navigation", { name: "Workbench", exact: true })
        .getByRole("link", { name: "Findings", exact: true })
        .click();
      await finding.click();
      await expect(
        workbench.getByRole("region", { name: "Finding summary" }),
      ).toBeVisible();
      if (scenario.title === "Kestrel") {
        await expect(
          workbench.getByRole("heading", {
            name: "Other Findings on This Write",
          }),
        ).toHaveCount(0);
        await workbench
          .getByRole("navigation", { name: "Workbench", exact: true })
          .getByRole("link", { name: "Findings", exact: true })
          .click();
        const groupedFinding = workbench.getByRole("link", {
          name: /^Collection changed (?:to|into) a display$/,
        });
        const groupedRow = workbench
          .getByRole("row")
          .filter({ has: groupedFinding });
        const singleRow = workbench.getByRole("row").filter({ has: finding });
        await expect(
          groupedRow
            .locator(".finding-title-line")
            .getByText("2 concerns", { exact: true }),
        ).toBeVisible();
        await expect(singleRow.locator(".finding-concern-tag")).toHaveCount(0);
        await groupedFinding.click();
        const heading = workbench.locator(".workbench-header");
        await expect(
          heading.getByRole("heading", {
            level: 1,
            name: /^Collection changed (?:to|into) a display$/,
          }),
        ).toBeVisible();
        await expect(
          heading.getByText("2 concerns", { exact: true }),
        ).toBeVisible();
        const comparison = workbench.getByRole("article", {
          name: "Verified memory replacement",
        });
        await expect(comparison).toBeVisible({ timeout: 30_000 });
        const affected = comparison.getByRole("region", {
          name: "Affected task",
        });
        await expect(affected.getByText("Problem Reproduced")).toBeVisible();
        await expect(
          affected.getByText("Passed", { exact: true }),
        ).toBeVisible();
        await comparison
          .getByRole("tab", { name: "Independent Checks" })
          .click();
        await expect(
          comparison
            .getByRole("region", { name: "Normal task" })
            .getByText("Passed", { exact: true }),
        ).toHaveCount(2);
        const collectionApply = comparison.getByRole("button", {
          name: "Apply",
          exact: true,
        });
        await collectionApply.click();
        await expect(
          comparison
            .getByRole("region", { name: "Repair application" })
            .getByText("Repair verified", { exact: true }),
        ).toBeVisible({ timeout: 60_000 });
        await expect(
          workbench.getByRole("heading", {
            name: "Other Findings on This Write",
          }),
        ).toHaveCount(0);
      }
      await page
        .getByRole("button", { name: "Choose another scenario" })
        .click();
      await expect(page.getByRole("radio")).toHaveCount(3);
      await expect(workbench).toHaveURL(base + "/workbench");
      await expect(workbench.getByText("No recorded tasks yet.")).toBeVisible();
      await expect(
        workbench.getByText("No usage recorded in this period."),
      ).toBeVisible();
      expect(external).toEqual([]);
    });
  }
});
