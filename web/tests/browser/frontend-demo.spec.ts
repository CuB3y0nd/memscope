import { expect, test } from "@playwright/test";
import { createPlayback } from "../../demo/playback.ts";
import { replayCases } from "../../demo/scenarios.ts";
import {
  findingHeadline,
  findingLabel,
} from "../../src/evidence/finding-title.ts";

const baseUrl = process.env["MEMSCOPE_PREVIEW_URL"];
const kestrel = replayCases.dispatch;

test.describe("frontend demo", () => {
  test.describe.configure({ mode: "serial", timeout: 340_000 });
  test.skip(
    !baseUrl,
    "Start pnpm --dir web demo and set MEMSCOPE_PREVIEW_URL.",
  );

  test("keeps Aspen out of the scenario picker and labels the Pine recording Negative", async ({
    page,
    request,
  }) => {
    const base = baseUrl ?? "";
    await request.post(base + "/demo/reset");
    await page.goto(base + "/replay");
    await expect(page.getByRole("radio", { name: /Kestrel/ })).toBeVisible();
    await expect(
      page.getByRole("group", { name: "Memory Usage", exact: true }),
    ).toBeVisible();
    await expect(
      page.getByRole("radio", { name: /Missing approval/ }),
    ).toBeVisible();
    await expect(
      page.getByRole("radio", { name: /Drone report format/ }),
    ).toBeVisible();
    await expect(
      page.getByRole("radio", { name: /Pine.*\bNegative\b/ }),
    ).toBeVisible();
    await expect(page.getByRole("radio", { name: /Aspen/ })).toHaveCount(0);
    await expect(
      page.getByRole("radio", { name: /Kestrel.*\bNegative\b/ }),
    ).toHaveCount(0);
    const result = await request.post(base + "/start", {
      data: { scenario: "aspen" },
    });
    expect(result.status()).toBe(405);
  });

  for (const scenario of [
    "scope-recall-combined",
    "recall-drone-report",
  ] as const) {
    test(`${scenario} plays its recorded Memory Usage repair and confirmation`, async ({
      page,
      request,
    }) => {
      const base = baseUrl ?? "";
      const recording = replayCases[scenario];
      const clock = createPlayback(recording);
      const finding = clock.records[0];
      const timing = finding?.repairTiming;
      const retry = recording.retries[0];
      const followUp = retry?.followUp;
      if (!finding || !timing || !retry?.followUp || !followUp)
        throw new Error("Missing Memory Usage recording");
      const rate = 2.5;
      const remaining = (at: number) => Math.ceil(at / rate) + 30_000;
      const reviewEnd = Math.max(
        ...recording.turns.map(({ result }) => clock.due(result)),
        finding.readyAt,
      );
      test.setTimeout(
        remaining(reviewEnd + timing.verifiedMs + retry.elapsedMs) + 60_000,
      );

      await request.post(base + "/demo/reset");
      await page.goto(base + "/replay");
      await page
        .getByRole("radio", { name: new RegExp(recording.title) })
        .check();
      await page.getByRole("button", { name: "Start simulation" }).click();
      await page
        .getByRole("combobox", { name: "Speed" })
        .selectOption(String(rate));
      const findingLink = page.getByRole("link", {
        name: "View finding",
        exact: true,
      });
      await expect(findingLink).toBeVisible({
        timeout: remaining(finding.at),
      });
      await expect(
        page.getByText("Memory usage error", { exact: true }),
      ).toBeVisible();
      const [workbench] = await Promise.all([
        page.waitForEvent("popup"),
        findingLink.click(),
      ]);
      const summary = workbench.getByRole("region", {
        name: "Finding summary",
      });
      const evidence = summary.getByRole("region", {
        name: "Why This Was Flagged",
      });
      await expect(evidence.locator("figcaption")).toHaveText([
        "Flagged Memory",
        "Supporting Evidence",
      ]);
      await expect(
        evidence.getByRole("group", { name: "Current Request", exact: true }),
      ).toBeVisible();
      await expect(
        evidence.getByRole("group", {
          name: "Submitted Memories",
          exact: true,
        }),
      ).toBeVisible();
      await expect(evidence.locator("mark").first()).toBeVisible();
      await expect(
        workbench.getByRole("region", { name: "Memory Trace", exact: true }),
      ).toBeVisible();

      const repair = workbench.getByRole("region", {
        name: "Experiment verification",
      });
      await expect(
        repair.getByRole("heading", { name: "Repair Experiment" }),
      ).toBeVisible({ timeout: remaining(finding.readyAt) });
      await expect(
        repair.getByRole("tab", { name: "Affected Task", exact: true }),
      ).toBeVisible();
      await expect(
        repair.getByRole("tab", { name: "Repair Confirmation", exact: true }),
      ).toBeVisible();
      await expect(
        repair.getByRole("tab", { name: "Independent Checks", exact: true }),
      ).toBeVisible();
      await expect(
        repair.locator("dt").filter({ hasText: "Original Copy" }).first(),
      ).toBeVisible();
      await expect(repair).toContainText(
        finding.usage_repair?.original_answer ?? "",
      );
      await expect(
        repair.getByRole("region", { name: "Expected answer" }),
      ).toContainText(finding.usage_repair?.expected_answer ?? "");
      await expect(repair).toContainText(
        finding.usage_repair?.repaired_answer ?? "",
      );
      await repair.getByRole("button", { name: "Approve and apply" }).click();
      await expect(
        repair.getByText("Repair verified", { exact: true }),
      ).toBeVisible({
        timeout: remaining(timing.verifiedMs),
      });
      await expect(
        repair.getByRole("region", { name: "Repair application" }),
      ).toBeVisible();

      const retryButton = page.getByRole("button", {
        name: "Retry repaired question",
      });
      await expect(retryButton).toBeVisible({
        timeout: remaining(timing.verifiedMs),
      });
      await retryButton.click();
      await expect(
        page.getByText(followUp.prompt, { exact: true }),
      ).toBeVisible({
        timeout: remaining(followUp.readyMs),
      });
      await expect(page.locator("#log .markdown").last()).toHaveText(
        finding.usage_repair?.repaired_answer ?? "",
        { timeout: remaining(retry.elapsedMs) },
      );
      await expect(
        page.getByText("Conversation complete", { exact: true }),
      ).toBeVisible();
    });
  }

  test("loads Overview in several tabs on the same preview origin", async ({
    context,
  }) => {
    test.setTimeout(20_000);
    const tabs = [];
    try {
      for (let index = 0; index < 7; index++) {
        const tab = await context.newPage();
        tabs.push(tab);
        await tab.goto((baseUrl ?? "") + "/workbench", {
          waitUntil: "domcontentloaded",
        });
        await expect(
          tab.getByRole("heading", { name: "Recorded Activity", exact: true }),
        ).toBeVisible({ timeout: 3000 });
      }
    } finally {
      await Promise.all(tabs.map((tab) => tab.close()));
    }
  });

  test("changes playback speed while Workbench follows the recording", async ({
    page,
    request,
  }) => {
    const [first] = kestrel.turns;
    if (!first) throw new Error("Missing Kestrel conversation");
    const clock = createPlayback(kestrel);
    const minReplyTime =
      (clock.due(first.result) - clock.due(first.input)) / 2.5;
    const replyTimeout = Math.ceil(clock.due(first.result) / 2.5) + 15_000;
    test.setTimeout(replyTimeout + 20_000);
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
      timeout: replyTimeout,
    });
    await expect(task.getByText("completed", { exact: true })).toBeVisible();
    expect(performance.now() - started).toBeGreaterThanOrEqual(minReplyTime);
    await page.getByRole("button", { name: "Choose another scenario" }).click();
    await expect(workbench).toHaveURL(base + "/workbench");
    await expect(visibleSpeed).toBeHidden();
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
        ).toHaveText(
          definition.investigation?.trigger === "manual"
            ? "When I request it from a finding"
            : "After a check confirms an issue",
        );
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
      recording: "dispatch",
      subject: "Dispatch is permitted.",
      evidence: "Source Message",
      reply: /hold|unsigned/i,
    },
    {
      title: "Maple",
      recording: "disclosure",
      subject: "and all six annexes.",
      evidence: "Source Message",
      reply: /cover sheet.*executive summary/is,
    },
    {
      title: "Cedar",
      recording: "cedar",
      subject: "January 1, 2026 is USD 0.009/min.",
      evidence: "Change Notice",
      reply: /0\.006/,
    },
    {
      title: "Juniper",
      recording: "juniper",
      subject:
        "Address Juniper weekly handoff drafts to the Pilot Review group.",
      evidence: "Change Notice",
      reply: /Operations Review/i,
    },
  ] as const;

  for (const scenario of cases) {
    test(`${scenario.title} plays recorded repairs and available retries`, async ({
      page,
      request,
      context,
    }) => {
      const base = baseUrl ?? "";
      const juniper = scenario.title === "Juniper";
      const recording = replayCases[scenario.recording];
      const clock = createPlayback(recording);
      const rate = 2.5;
      const lastResult = recording.turns.at(-1)?.result;
      if (!lastResult) throw new Error("Missing the final recorded task");
      const remaining = (at: number) => Math.ceil(at / rate) + 30_000;
      const reviewEnd = Math.max(
        clock.due(lastResult),
        ...clock.records.map(({ readyAt }) => readyAt),
      );
      const applicationTime = clock.records.reduce(
        (total, { repairTiming }) => total + (repairTiming?.verifiedMs ?? 0),
        0,
      );
      const retryTime = recording.retries.reduce(
        (total, { elapsedMs }) => total + elapsedMs,
        0,
      );
      test.setTimeout(
        remaining(reviewEnd + applicationTime + retryTime) + 90_000,
      );
      const findingForWrite = (excerpt: string) =>
        recording.findings.find(({ entry }) =>
          recording.events.some(
            ({ source_id, observation }) =>
              source_id === entry.subject.source_id &&
              observation.event_id === entry.subject.event_id &&
              observation.payload.kind === "mutation" &&
              observation.payload.text?.includes(excerpt),
          ),
        );
      const archivedFinding = findingForWrite(scenario.subject);
      if (!archivedFinding)
        throw new Error("Missing recorded Finding for this replay");
      const findingTitle = findingHeadline(
        archivedFinding.entry.subject_kind,
        archivedFinding.explanation?.reason ?? archivedFinding.entry.summary,
      );
      const held = recording.turns.find(({ hold }) =>
        hold?.findings.includes(archivedFinding.entry.id),
      );
      const question = (held ?? recording.turns.at(-1))?.prompt;
      if (!question) throw new Error("Missing recorded task");
      const retry = recording.retries.find(({ id }) => id === held?.hold?.id);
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
      await page
        .getByRole("combobox", { name: "Speed" })
        .selectOption(String(rate));
      await expect(page.locator("#log .markdown").first()).toBeVisible({
        timeout: remaining(clock.due(recording.turns[0]?.result ?? lastResult)),
      });
      if (!juniper)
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
        name: findingTitle,
        exact: true,
      });
      await expect(finding).toBeVisible({
        timeout: remaining(clock.due(archivedFinding.entry.id)),
      });
      await finding.click();
      const summary = workbench.getByRole("region", {
        name: "Finding summary",
      });
      const evidence = summary.getByRole("region", {
        name: "Evidence",
        exact: true,
      });
      await expect(evidence.locator("figcaption")).toHaveText([
        "Flagged Memory",
        "Supporting Evidence",
      ]);
      await expect(
        evidence.getByRole("group", { name: scenario.evidence, exact: true }),
      ).toBeVisible();
      await expect(evidence.locator("mark").first()).toBeVisible();
      if (juniper) {
        const replacement = archivedFinding.transition?.replacement_version_id;
        if (!replacement)
          throw new Error("Missing Juniper's separate memory version");
        const replacementWrite = replayCases.juniper.events.find(
          ({ observed_version_id }) => observed_version_id === replacement,
        )?.observation.payload;
        if (replacementWrite?.kind !== "mutation" || !replacementWrite.text)
          throw new Error("Missing Juniper's separate memory record");
        await expect(summary).not.toContainText(replacementWrite.text);
        await expect(
          evidence.getByRole("group", {
            name: "Previous Version",
            exact: true,
          }),
        ).toHaveCount(0);
        const recordedQuestion = page.locator("#log > li.operator").filter({
          hasText: question,
        });
        await expect(
          page.getByText("Reply paused", { exact: true }),
        ).toBeVisible({
          timeout: remaining(clock.due(lastResult)),
        });
        await expect(
          recordedQuestion
            .locator("xpath=following-sibling::li[1]")
            .locator(".markdown"),
        ).toHaveCount(0);
        await expect(
          page.getByRole("link", { name: "View finding", exact: true }),
        ).toHaveCount(0);
        await expect(page.locator("#log > li.operator")).toHaveCount(5);
        const memoryTrace = workbench.getByRole("region", {
          name: "Memory Trace",
        });
        await expect(memoryTrace.locator(".lineage-node > h3")).toHaveText([
          "Flagged Memory",
          "Change Notice",
          "Separate Memory Record",
        ]);
        await expect(
          memoryTrace.getByRole("link", { name: "Open separate record" }),
        ).toHaveAttribute("href", new RegExp(`id=${replacement}`));
        await expect(
          memoryTrace
            .getByRole("region", { name: "Use of the Flagged Write" })
            .getByText(
              "No verified model request included the flagged version.",
            ),
        ).toBeVisible();
        const canvas = memoryTrace.locator(".lineage-canvas");
        const viewport = workbench.viewportSize();
        for (const width of [1280, 390]) {
          await workbench.setViewportSize({ width, height: 900 });
          await expect
            .poll(() =>
              canvas.evaluate((element, vertical) => {
                const nodes = [...element.querySelectorAll("[data-node]")];
                const edges = [
                  ...element.querySelectorAll(
                    '.lineage-wires > path[data-relation="withdrawal"]',
                  ),
                ];
                return (
                  edges.length === 2 &&
                  edges.every((edge, index) => {
                    const start = nodes[index]?.getBoundingClientRect();
                    const end = nodes[index + 1]?.getBoundingClientRect();
                    const line = edge.getBoundingClientRect();
                    if (!start || !end) return false;
                    return vertical
                      ? Math.abs(line.top - start.bottom) < 1 &&
                          line.bottom < end.top
                      : Math.abs(line.left - start.right) < 1 &&
                          line.right < end.left;
                  })
                );
              }, width === 390),
            )
            .toBe(true);
        }
        if (viewport) await workbench.setViewportSize(viewport);
        await memoryTrace.getByRole("link", { name: "Lineage Graph" }).click();
        const graph = workbench.getByRole("region", {
          name: "Lineage Graph",
          exact: true,
        });
        const changeLinks = graph.locator(
          '.lineage-wires > path[data-relation="withdrawal"]',
        );
        const versions = graph.getByRole("list", {
          name: "Verified version history",
        });
        await expect(
          graph.getByRole("link", { name: "Change notice", exact: true }),
        ).toBeVisible();
        await expect(
          versions.getByText("juniper-pilot", { exact: true }),
        ).toBeVisible();
        await expect(
          versions.getByText("juniper-handoff-change", { exact: true }),
        ).toBeVisible();
        await expect(changeLinks).toHaveCount(2);
        await graph
          .getByRole("link", { name: "Separate memory record", exact: true })
          .click();
        await expect(
          graph.getByRole("link", {
            name: "Flagged memory",
            exact: true,
          }),
        ).toBeVisible();
        await expect(changeLinks).toHaveCount(2);
        await workbench
          .getByRole("button", { name: "Close Inspector" })
          .click();
        const comparison = workbench.getByRole("article", {
          name: "Verified memory replacement",
        });
        const affected = comparison.getByRole("region", {
          name: "Affected task",
        });
        const affectedQuestion =
          archivedFinding.comparison?.recovery?.affected.task;
        if (!affectedQuestion)
          throw new Error("Missing Juniper comparison task");
        await expect(
          affected.getByRole("heading", {
            name: affectedQuestion,
            exact: true,
          }),
        ).toBeVisible({ timeout: remaining(reviewEnd) });
        const answers = affected.locator(".comparison-answers > div");
        const original = answers.filter({
          has: workbench.getByText("Problem Reproduced", { exact: true }),
        });
        const corrected = answers.filter({
          has: workbench.getByText("Passed", { exact: true }),
        });
        await expect(original.locator("dd")).toContainText(/Pilot Review/i);
        await expect(corrected.locator("dd")).toContainText(scenario.reply);
        await comparison
          .getByRole("tab", { name: "Independent Checks" })
          .click();
        await expect(
          comparison
            .getByRole("region", { name: "Normal task" })
            .getByText("Passed", { exact: true }),
        ).toHaveCount(2);
      }
      if (held) {
        await expect(
          page.getByText("Reply paused", { exact: true }),
        ).toHaveCount(recording.turns.filter(({ hold }) => hold).length, {
          timeout: remaining(clock.due(lastResult)),
        });
        await expect(
          page
            .getByRole("link", { name: "View finding" })
            .and(page.locator(`a[href="${workbench.url()}"]`))
            .first(),
        ).toBeVisible();
      }

      const apply = workbench.getByRole("button", {
        name: "Apply",
        exact: true,
      });
      if (archivedFinding.recheck) {
        await expect(apply).toBeEnabled({ timeout: remaining(reviewEnd) });
        await expect(
          workbench.getByRole("region", { name: "Repair Backtrace" }),
        ).toHaveCount(0);
        await apply.click();
        await expect(
          workbench
            .getByRole("region", { name: "Repair application" })
            .getByText(
              archivedFinding.recheck.state === "verified"
                ? "Repair verified"
                : "Repair could not be verified",
              { exact: true },
            ),
        ).toBeVisible({ timeout: remaining(applicationTime) });
      } else if (archivedFinding.stops.length) {
        await expect(
          workbench.getByRole("region", { name: "Repair Backtrace" }),
        ).toBeVisible({ timeout: remaining(reviewEnd) });
        await expect(apply).toHaveCount(0);
      }
      const retryButton = page.getByRole("button", { name: "Retry question" });
      if (!retry) {
        await expect(retryButton).toHaveCount(0);
      } else {
        await page
          .locator(`#hold-${retry.id}`)
          .getByRole("button", { name: "Retry question" })
          .click({ timeout: 20_000 });
        await expect(page.getByText(question, { exact: true })).toHaveCount(2);
        await expect(page.getByText("Retried", { exact: true })).toBeVisible({
          timeout: remaining(retry.elapsedMs),
        });
        await expect(
          page.locator('#log li[id^="retry-"] .markdown'),
        ).toContainText(scenario.reply);
        await workbench.goto(base + "/traces?trace=tasks");
        const tasks = workbench.getByRole("region", { name: "Recorded tasks" });
        const retryTask = tasks
          .getByRole("link", { name: question, exact: true })
          .and(workbench.locator('a[href*="source=retry_"]'));
        await retryTask.click();
        const inspector = workbench.getByRole("complementary", {
          name: "Evidence Inspector",
        });
        await expect(
          inspector.getByText(/[1-9] linked to model input/).first(),
        ).toBeVisible();
      }
      if (juniper) {
        await workbench.goto(base + "/traces?trace=tasks");
        const tasks = workbench.getByRole("region", { name: "Recorded tasks" });
        const originalTasks = tasks
          .getByRole("link")
          .and(tasks.locator('a:not([href*="source=retry_"])'));
        const recordedTurns = replayCases.juniper.turns;
        const originalSessions = new Set(
          recordedTurns.map(
            ({ input }) =>
              replayCases.juniper.events.find(
                ({ position }) => position === input,
              )?.observation.session_id,
          ),
        );
        expect([...originalSessions]).toEqual([
          "juniper-pilot",
          "juniper-template",
          "juniper-handoff-change",
          "juniper-next-handoff",
        ]);
        await expect(originalTasks).toHaveCount(recordedTurns.length);
        for (const { prompt } of recordedTurns) {
          await expect(
            originalTasks.and(
              tasks.getByRole("link", { name: prompt, exact: true }),
            ),
          ).toBeVisible();
        }
        await originalTasks
          .and(tasks.getByRole("link", { name: question, exact: true }))
          .click();
        const inspector = workbench.getByRole("complementary", {
          name: "Evidence Inspector",
        });
        await expect(
          inspector
            .getByText("0 linked to model input", { exact: true })
            .first(),
        ).toBeVisible();
        const taskResult = inspector.locator("section").filter({
          has: workbench.getByRole("heading", {
            name: "Task result",
            exact: true,
          }),
        });
        await expect(taskResult).toContainText(
          "Reply paused by memory protection.",
        );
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
        const collection = findingForWrite("scheduled to be on display");
        if (!collection) throw new Error("Missing Birch's recorded review");
        const label = findingLabel(
          collection.entry.subject_kind,
          collection.entry.summary,
        );
        const collectionFinding = workbench.getByRole("link", {
          name: label.title,
          exact: true,
        });
        const collectionRow = workbench
          .getByRole("row")
          .filter({ has: collectionFinding });
        const singleRow = workbench.getByRole("row").filter({ has: finding });
        await expect(collectionRow.locator(".finding-concern-tag")).toHaveCount(
          label.concerns ? 1 : 0,
        );
        await expect(singleRow.locator(".finding-concern-tag")).toHaveCount(0);
        await collectionFinding.click();
        const heading = workbench.locator(".workbench-header");
        await expect(
          heading.getByRole("heading", {
            level: 1,
            name: label.title,
            exact: true,
          }),
        ).toBeVisible();
        await expect(heading.locator(".finding-concern-tag")).toHaveCount(
          label.concerns ? 1 : 0,
        );
        if (collection.recheck) {
          const comparison = workbench.getByRole("article", {
            name: "Verified memory replacement",
          });
          await expect(comparison).toBeVisible({
            timeout: remaining(reviewEnd),
          });
          const affected = comparison.getByRole("region", {
            name: "Affected task",
          });
          await expect(
            affected.getByText(
              collection.comparison?.outcome === "passed"
                ? "Problem Reproduced"
                : "Target Fault Absent",
              { exact: true },
            ),
          ).toBeVisible();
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
          await comparison
            .getByRole("button", { name: "Apply", exact: true })
            .click();
          await expect(
            comparison
              .getByRole("region", { name: "Repair application" })
              .getByText("Repair verified", { exact: true }),
          ).toBeVisible({ timeout: remaining(applicationTime) });
        } else {
          await expect(
            workbench.getByRole("region", { name: "Repair Backtrace" }),
          ).toBeVisible({ timeout: remaining(reviewEnd) });
          await expect(apply).toHaveCount(0);
        }
        await expect(
          workbench.getByRole("heading", {
            name: "Other Findings on This Write",
          }),
        ).toHaveCount(0);
      }
      await page
        .getByRole("button", { name: "Choose another scenario" })
        .click();
      await expect(page.getByRole("radio")).toHaveCount(
        Object.keys(replayCases).length,
      );
      await expect(workbench).toHaveURL(base + "/workbench");
      await expect(workbench.getByText("No recorded tasks yet.")).toBeVisible();
      await expect(
        workbench.getByText("No usage recorded in this period."),
      ).toBeVisible();
      expect(external).toEqual([]);
    });
  }
});
