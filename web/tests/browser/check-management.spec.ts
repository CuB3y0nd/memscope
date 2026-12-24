import { expect, test } from "@playwright/test";
import {
  checkReference,
  registeredDefinition,
} from "../../src/journal/evidence/check";
import {
  chooseOption,
  completionDefinition,
  credentials,
  execution,
  inspector,
  url,
  signIn,
} from "./workbench";

test("manages a completion check through approval, revision and revocation", async ({
  page,
}) => {
  test.skip(!process.env["MEMSCOPE_TEST_CHECKS"]);
  const { baseUrl } = credentials();
  await page.goto(`${baseUrl}/checks`);
  await signIn(page);
  await page.getByRole("button", { name: "New check" }).click();
  const editor = page.getByRole("dialog");
  await chooseOption(editor.getByLabel("Preset"), "Task Completion");
  const question = editor.getByLabel("Check question");
  await expect(question).toHaveValue(completionDefinition.statement);
  await expect(question).not.toBeEditable();
  await expect(editor.getByText("Analyst investigation")).toHaveCount(0);
  const name = "Completion in a browser";
  await editor.getByLabel("Check name").fill(name);
  const trigger = editor.getByLabel("Queue a check");
  await expect(trigger).toHaveText("When I select a recording");
  const denied = await page.request.post(`${baseUrl}/v1/checks/approvals`, {
    headers: { Origin: baseUrl },
    data: {
      name,
      preset: "task_completion",
      question: { kind: "preset" },
      source_id: execution,
      mode: "selected",
      request_id: crypto.randomUUID(),
      replaces: null,
      investigation: completionDefinition.investigation,
    },
  });
  expect(denied.status()).toBe(403);
  const approval = () =>
    page.waitForResponse(
      (response) =>
        response.url().endsWith("/v1/checks/approvals") &&
        response.request().method() === "POST",
    );
  const created = approval();
  await editor.getByRole("button", { name: "Approve check" }).click();
  const original = checkReference.parse(await (await created).json());
  const detail = page.getByRole("article", { name });
  await expect(detail.getByRole("region", { name: "Triggers" })).toContainText(
    "When I select a recording",
  );
  await detail.getByRole("button", { name: "Edit check" }).click();
  await chooseOption(trigger, "On matching task results after approval");
  await page.setViewportSize({ width: 390, height: 800 });
  expect(
    await editor.evaluate((element) => element.scrollWidth),
  ).toBeLessThanOrEqual(391);
  const changed = approval();
  await editor.getByRole("button", { name: "Approve revision" }).click();
  const next = checkReference.parse(await (await changed).json());
  expect(next.revision).toBe("2");
  await expect(detail.getByRole("region", { name: "Triggers" })).toContainText(
    "On matching task results after approval",
  );
  const historical = await page.request.get(
    `${baseUrl}/v1/checks/approvals/${original.id}/${original.revision}`,
  );
  expect(historical.ok()).toBe(true);
  expect(registeredDefinition.parse(await historical.json()).statement).toBe(
    completionDefinition.statement,
  );
  await detail.getByRole("button", { name: "Edit check" }).click();
  page.once("dialog", (dialog) => dialog.accept());
  await editor.getByRole("button", { name: "Disable check" }).click();
  await expect(editor).toHaveCount(0);
  await expect(page.getByRole("link", { name })).toHaveCount(0);
});

test("opens Checks after signing in to the Workbench", async ({ page }) => {
  test.skip(!process.env["MEMSCOPE_TEST_CHECKS"]);
  const { baseUrl } = credentials();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`${baseUrl}/checks`);
  await expect(page.getByLabel("Workbench access token")).toBeVisible();
  await expect(page.getByRole("button", { name: "New check" })).toHaveCount(0);
  const denied = await page.request.get(`${baseUrl}/v1/checks/sources`);
  expect(denied.status()).toBe(401);
  await signIn(page);
  const create = page.getByRole("button", { name: "New check" });
  await create.click();
  const editor = page.getByRole("dialog", { name: "New check" });
  const preset = editor.getByLabel("Preset");
  await chooseOption(preset, "Task Behavior");
  await expect(editor.getByLabel("Queue a check")).toBeDisabled();
  await expect(editor.getByLabel("Check question")).toBeEditable();
  await expect(
    editor.getByRole("group", { name: "Independent reference" }),
  ).toBeVisible();
  await expect(
    editor.getByLabel("Allow my independent statement as a reference"),
  ).not.toBeChecked();
  await chooseOption(preset, "Effective State");
  await expect(editor.getByLabel("Check question")).toHaveValue(
    /Preserve current facts/,
  );
  const position = await editor.boundingBox();
  expect((position?.x ?? 0) + (position?.width ?? 0) / 2).toBeCloseTo(720);
  const oldUrl = page.url();
  await editor.getByRole("button", { name: "Cancel" }).click();
  await expect(editor).toHaveCount(0);
  await expect(create).toBeFocused();
  expect(page.url()).toBe(oldUrl);
});

test("authors a registered check with independent investigation settings", async ({
  page,
}) => {
  test.skip(!process.env["MEMSCOPE_TEST_CHECKS"]);
  const { baseUrl } = credentials();
  await page.goto(`${baseUrl}/checks`);
  await signIn(page);
  await page.getByRole("button", { name: "New check" }).click();
  const editor = page.getByRole("dialog");
  await chooseOption(editor.getByLabel("Preset"), "Memory Integrity");
  const question =
    "Does the memory keep the original speaker and any uncertainty?";
  const inquiry =
    "What would distinguish a mistaken speaker from a missing qualification?";
  await expect(editor.getByLabel("Check name")).toHaveValue("Memory Integrity");
  const title = "speaker-uncertainty";
  await editor.getByLabel("Check name").fill(title);
  const condition = editor.getByRole("textbox", {
    name: "Check question",
    exact: true,
  });
  const startingEvidence = editor.getByRole("group", {
    name: "Initial evidence for the Analyst",
  });
  await expect(startingEvidence).toBeVisible();
  const investigation = editor.getByLabel("Investigation question (optional)");
  await expect(condition).toHaveValue(
    /^Does the stored memory preserve the meaning of its sources,/,
  );
  await condition.fill(question);
  await investigation.fill(inquiry);
  const queue = editor.getByLabel("Queue a check");
  const prepare = editor.getByLabel("Prepare an investigation");
  await queue.click();
  await expect(page.getByRole("option")).toHaveText([
    "When I select a recording",
    "On matching writes after approval",
  ]);
  await page.keyboard.press("Escape");
  await prepare.click();
  await expect(page.getByRole("option")).toHaveText([
    "When I request it from a finding",
    "After an independent check confirms an issue",
  ]);
  await page.keyboard.press("Escape");
  await chooseOption(queue, "On matching writes after approval");
  await chooseOption(prepare, "After an independent check confirms an issue");
  await editor.getByText("Preview on recorded evidence").click();
  await editor
    .getByRole("radio", { name: /The user booked a train ticket/ })
    .check();
  const previewButton = editor.getByRole("button", { name: "Preview check" });
  await previewButton.click();
  const preview = editor.getByRole("region", {
    name: "Check evidence preview",
  });
  await expect(preview).toContainText("1 independent review request");
  const fields = preview.getByRole("listitem");
  await expect(fields).toHaveCount(5);
  await expect(preview.getByRole("link")).toHaveCount(2);
  await expect(
    preview.getByRole("link", { name: "Open extraction" }),
  ).toBeVisible();
  await expect(preview).toContainText("Only the inputs to this write");
  await expect(fields.nth(0)).toContainText("The user booked a train ticket.");
  await expect(fields.nth(1)).toContainText("I have not booked anything.");
  await expect(
    fields.nth(1).getByRole("link", { name: "Open extraction" }),
  ).toBeVisible();
  await expect(fields.nth(2)).toContainText("The user is planning a trip.");
  await expect(fields.nth(3)).toContainText("I like trains.");
  await expect(fields.nth(4)).toContainText("2026-05-10");
  const empty = preview.getByText("2 empty extraction inputs");
  await empty.click();
  await expect(
    preview.getByText(/Recently extracted memories · Existing memories/),
  ).toBeVisible();
  await empty.click();
  const reviewed = await preview.innerText();
  await editor
    .getByRole("checkbox", { name: /Reviewed source message/ })
    .uncheck();
  await editor.getByRole("checkbox", { name: /Verified model use/ }).check();
  await expect(preview).toHaveCount(0);
  await previewButton.click();
  await expect(preview).toHaveText(reviewed, { useInnerText: true });
  await editor.getByRole("button", { name: "Approve check" }).click();

  const detail = page.getByRole("article", { name: title });
  const savedTriggers = detail.getByRole("region", { name: "Triggers" });
  await expect(editor).toHaveCount(0);
  await expect(detail.getByText(question, { exact: true })).toBeVisible();
  await expect(savedTriggers).toContainText(
    "On matching writes after approval",
  );
  const analyst = detail.getByRole("region", { name: "Analyst investigation" });
  await expect(analyst).toContainText("Stored memory, Verified model use");
  await expect(analyst).toContainText(inquiry);
  await expect(savedTriggers).toContainText(
    "After an independent check confirms an issue",
  );
  await page.reload();
  await detail.getByRole("button", { name: "Edit check" }).click();
  await expect(editor.getByLabel("Preset")).toHaveText("Memory Integrity");
  await expect(editor.getByLabel("Preset")).toBeDisabled();
  await expect(startingEvidence).toBeVisible();
  await expect(condition).toHaveValue(question);
  await expect(investigation).toHaveValue(inquiry);
  await expect(queue).toHaveText("On matching writes after approval");
  await expect(
    editor.getByRole("checkbox", { name: /Reviewed source message/ }),
  ).not.toBeChecked();
  await expect(
    editor.getByRole("checkbox", { name: /Verified model use/ }),
  ).toBeChecked();
  await expect(prepare).toHaveText(
    "After an independent check confirms an issue",
  );
  await chooseOption(queue, "When I select a recording");
  await startingEvidence
    .getByRole("checkbox", { name: /Verified model use/ })
    .uncheck();
  await startingEvidence
    .getByRole("checkbox", { name: /Reviewed source message/ })
    .check();
  await editor.getByRole("button", { name: "Approve revision" }).click();
  await expect(editor).toHaveCount(0);
  await expect(savedTriggers).toContainText("When I select a recording");
  await expect(analyst).toContainText("Stored memory, Reviewed source message");
  await expect(savedTriggers).toContainText(
    "After an independent check confirms an issue",
  );
  await detail.getByRole("button", { name: "Edit check" }).click();
  page.once("dialog", (dialog) => dialog.accept());
  await editor.getByRole("button", { name: "Disable check" }).click();
  await expect(editor).toHaveCount(0);
  await expect(page.getByRole("link", { name: title })).toHaveCount(0);
});

test("authors a registered check from a write and publishes the independently reviewed excerpts", async ({
  page,
}) => {
  test.skip(!process.env["MEMSCOPE_TEST_CHECKS"]);
  const name = "Booking certainty";
  const memory = "The user booked a train ticket.";
  await page.goto(url());
  await signIn(page);
  const write = page
    .getByRole("region", { name: "Recorded activity" })
    .getByRole("listitem")
    .filter({ hasText: memory });
  await write.getByRole("link", { name: "Memory write" }).click();
  await inspector(page)
    .getByRole("button", { name: "Create a check for this recording" })
    .click();
  const editor = page.getByRole("dialog", { name: "New check" });
  await expect(editor.getByLabel("Preset")).toHaveText("Memory Integrity");
  await expect(editor.getByLabel("Preset")).toBeDisabled();
  await editor.getByLabel("Check name").fill(name);
  await editor.getByRole("button", { name: "Approve check" }).click();
  const run = page.getByRole("dialog", { name: "Check this memory write" });
  await expect(run.getByRole("heading", { name })).toBeVisible();
  await expect(
    run.getByRole("region", { name: "Check evidence preview" }),
  ).toContainText(memory);
  await run.getByRole("button", { name: "Run check", exact: true }).click();
  await expect(run.getByText("Your assessment")).toBeVisible();
  await run.getByRole("button", { name: "Close Run check" }).click();
  await page.getByRole("link", { name: "Trigger", exact: true }).click();
  await page.reload();
  const work = page
    .getByRole("list", { name: "Outstanding checks" })
    .getByRole("listitem")
    .filter({ hasText: name });
  await work.getByRole("button", { name: "Inspect evidence" }).click();
  const pending = page.getByRole("dialog", { name: "Review check" });
  await expect(pending).toContainText(memory);
  await pending.getByRole("radio", { name: "Meaning changed" }).check();
  const publish = pending.getByRole("button", { name: "Publish finding" });
  await pending
    .getByLabel("Why was this flagged?")
    .fill(
      "A train ticket was never booked\nThe user explicitly denied booking anything.",
    );
  await expect(publish).toBeDisabled();
  await pending.getByRole("button", { name: "Use full memory" }).click();
  await pending.getByText("Paste an exact excerpt").click();
  const excerpt = pending.getByLabel("Conversation input excerpt");
  await excerpt.fill("I bought a ticket.");
  await excerpt.blur();
  await expect(pending.getByRole("alert")).toContainText("exact words");
  await expect(publish).toBeDisabled();
  await excerpt.fill("I have not booked anything.");
  await excerpt.blur();
  await expect(pending.locator("mark")).toHaveText([
    memory,
    "I have not booked anything.",
  ]);
  await publish.click();
  await expect(
    pending.getByRole("link", { name: "Open finding" }),
  ).toBeVisible();
  await expect(work).toHaveCount(0);
  await pending.getByRole("button", { name: "Close Run check" }).click();
  await page
    .getByRole("table", { name: "Approved checks" })
    .getByRole("link", { name, exact: true })
    .click();
  await page
    .getByRole("article", { name })
    .getByRole("button", { name: "Edit check" })
    .click();
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Disable check" }).click();
  await expect(work).toHaveCount(0);
});
