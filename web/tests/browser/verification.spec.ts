import { expect, test } from "@playwright/test";
import { findingExperiments } from "../../src/journal/evidence/experiment";
import { chooseOption, credentials, inspector, signIn } from "./workbench";

test("opens a persisted comparison from home with the actual checks and gaps", async ({
  page,
}) => {
  const finding = process.env["MEMSCOPE_TEST_COMPARISON"];
  test.skip(!finding);

  await page.goto(credentials().baseUrl);
  await signIn(page);
  await page
    .getByRole("navigation", { name: "Workbench", exact: true })
    .getByRole("link", { name: "Findings", exact: true })
    .click();
  await expect(page.getByText("Open known reference")).toHaveCount(0);
  const inbox = page.getByRole("region", { name: "Findings" });
  const table = inbox.getByRole("table", { name: "Findings" });
  await expect(
    table.getByRole("columnheader", { name: "Status", exact: true }),
  ).toBeVisible();
  const filter = inbox.getByLabel("Search findings");
  await filter.fill("unmatched title");
  await expect(inbox.getByRole("status")).toHaveText(
    "No findings match these filters.",
  );
  await filter.fill("stored memory");
  await expect(table.getByRole("row")).toHaveCount(2);
  await chooseOption(inbox.getByLabel("Filter by check"), "Effective state");
  await inbox.getByRole("link", { name: /open comparison/ }).click();
  await expect(
    page.getByRole("region", { name: "Experiment verification" }),
  ).toBeVisible();
  expect(new URL(page.url()).searchParams.get("finding")).toBe(finding);
  await page.goBack();
  await inbox
    .getByRole("link", {
      name: "Stored memory failed an approved check",
      exact: true,
    })
    .click();
  const proposal = page.getByRole("region", { name: "Analyst Hypothesis" });
  await proposal.getByRole("button", { name: "Experiment Proposal" }).click();
  await expect(proposal).toContainText("Missing capture evidence");
  await expect(proposal.getByText("Cause not confirmed")).toHaveCount(0);
  await expect(proposal).toContainText("Where will I collect my order?");
  await expect(proposal).toContainText("When is my order due?");
  await proposal.getByRole("link", { name: "Published comparison" }).click();
  expect(new URL(page.url()).searchParams.get("finding")).toBe(finding);

  const verification = page.getByRole("region", {
    name: "Experiment verification",
  });
  const outcome = verification.getByRole("heading", {
    name: "There is not enough evidence to verify this change",
  });
  await expect(outcome).toBeVisible();
  const checks = verification.getByRole("group", {
    name: "Independent Checks",
  });
  const state = checks.getByRole("region", { name: "Stored Memory" });
  await expect(
    state.getByText("Problem Reproduced", { exact: true }),
  ).toBeVisible();
  await expect(state.getByText("Passed", { exact: true })).toBeVisible();
  await expect(
    state.getByRole("paragraph").filter({
      hasText: "Preserve current facts and distinguish historical facts",
    }),
  ).toBeVisible();
  await expect(
    state.getByText(/Recorded memories in this snapshot/),
  ).toHaveCount(0);
  const task = checks.getByRole("region", { name: "Affected Task" });
  await expect(task.getByText("Passed", { exact: true })).toHaveCount(2);
  await expect(
    task.getByText(/actual answer must meet the task requirements/),
  ).toBeVisible();

  const capture = verification.getByRole("region", { name: "Evidence gaps" });
  await expect(capture.getByText("Evidence still needed")).toBeVisible();
  await expect(
    capture.getByText(
      /Both copies.*did not confirm that recording had finished/,
    ),
  ).toBeVisible();
  await expect(verification.getByText("Arm position")).toHaveCount(0);
  await expect(
    verification.getByRole("button", { name: /approve|apply|reject/i }),
  ).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 760 });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(391);

  await page.reload();
  await expect(outcome).toBeVisible();
  const evidence = page.getByRole("region", { name: "Memory Trace" });
  const detail = inspector(page);
  await evidence
    .getByRole("link", { name: "View what the task asked" })
    .click();
  await expect(
    detail.getByRole("heading", { name: "Question", exact: true }),
  ).toBeVisible();
  await expect(
    detail.getByText("Where is the office?", { exact: true }),
  ).toBeVisible();
  await expect(
    detail.getByText("Recording details", { exact: true }),
  ).toHaveCount(0);
  await expect(detail.getByText(/office-history/)).toBeHidden();
  await detail.getByText("View recorded input", { exact: true }).click();
  const input = page.getByRole("dialog", { name: "Recorded Task Input" });
  await expect(input.getByText(/office-history/)).toBeVisible();
  await input
    .getByRole("button", { name: "Close Recorded Task Input" })
    .click();
  await detail.getByRole("button", { name: "Close Inspector" }).click();
  await evidence
    .getByRole("link", { name: "Open checked observation", exact: true })
    .click();
  await expect(
    detail.getByRole("heading", { name: "Captured state" }),
  ).toBeVisible();
  await detail.getByRole("link", { name: "View recorded memory" }).click();
  await expect(
    detail.getByText("Current office: South.", { exact: true }),
  ).toBeVisible();
  await detail.getByRole("button", { name: "Close Inspector" }).click();
  await expect(
    page.getByRole("region", { name: "Recorded activity" }),
  ).toHaveCount(0);

  await page.getByRole("button", { name: "Open navigation menu" }).click();
  await page.getByRole("link", { name: "Trigger", exact: true }).click();
  await expect(detail).toHaveCount(0);
  await expect(
    page.getByRole("heading", { name: "Trigger", exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: /^Effective state/ }).click();
  await page.reload();
  const check = page.getByRole("article", { name: /^Effective state/ });
  const triggers = check.getByRole("region", { name: "Triggers" });
  await expect(
    triggers.getByText("When I select a recording", { exact: true }),
  ).toBeVisible();
  await expect(
    check.getByRole("region", { name: "Check question" }),
  ).toContainText("Preserve current facts and distinguish historical facts");
  await expect(
    check.getByRole("button", { name: "Test on recorded evidence" }),
  ).toBeVisible();
});

test("reviews the verified edit and recorded answers on a live recovery", async ({
  page,
  playwright,
}) => {
  const finding = process.env["MEMSCOPE_TEST_RECOVERY"] ?? "";
  test.skip(!finding);
  const { baseUrl } = credentials();
  await page.goto(`${baseUrl}/findings`);
  await signIn(page);
  const inbox = page.getByRole("region", { name: "Findings" });
  await inbox
    .locator(`a[href*="${finding.split("/")[0] ?? ""}"]`)
    .first()
    .click();
  await page.getByRole("link", { name: "View comparison" }).click();

  const patch = page.getByRole("region", { name: "Memory change" });
  await expect(patch).toHaveCount(1);

  const authorized = await page.request.get(
    `${baseUrl}/v1/findings/${finding}/experiments`,
  );
  expect(authorized.ok()).toBe(true);
  const { experiments } = findingExperiments.parse(await authorized.json());
  const previous = page.getByText(/^Earlier comparison/);
  await expect(previous).toHaveCount(experiments.length - 1);
  for (const item of await previous.all()) await item.click();
  await expect(patch).toHaveCount(
    experiments.filter(({ recovery }) => recovery).length,
  );
  const answers = page.getByRole("region", { name: "Task answers and checks" });
  for (const { reference, recovery } of experiments) {
    if (!recovery) continue;
    const report = page.locator(
      `#comparison-${reference.id}-${reference.revision}`,
    );
    const edit = report.getByRole("region", { name: "Memory change" });
    await expect(edit.locator(".memory-change-before p").last()).toHaveText(
      recovery.original_memory,
    );
    await expect(edit.locator(".memory-change-after p").last()).toHaveText(
      recovery.replacement_memory,
    );
    await expect(edit.locator("del, ins").first()).toBeVisible();
    const tasks = report.getByRole("region", {
      name: "Task answers and checks",
    });
    // Hidden protected answers can have different wording on the two copies.
    // Compare each visible pair to its own authorized publication.
    const { affected, normal } = recovery;
    await expect(
      tasks.getByRole("heading", { name: affected.task }),
    ).toBeVisible();
    await expect(tasks.getByRole("term").first()).toContainText(
      "Original Copy",
    );
    await expect(tasks.getByRole("term").nth(1)).toContainText("With the Edit");
    const displayed = tasks.getByRole("definition");
    await expect(displayed).toHaveCount(2);
    await expect(displayed.first()).toContainText(
      answerWords(affected.original),
    );
    await expect(displayed.nth(1)).toContainText(
      answerWords(affected.corrected),
    );
    await tasks.getByRole("tab", { name: "Normal Task" }).click();
    const protectedTask = tasks.getByRole("region", { name: "Normal task" });
    await expect(protectedTask).toContainText(normal.task);
    const normalAnswers = protectedTask.getByRole("definition");
    await expect(normalAnswers).toHaveCount(
      normal.original === normal.corrected ? 1 : 2,
    );
    await expect(normalAnswers.first()).toContainText(
      answerWords(normal.original),
    );
    await expect(normalAnswers.last()).toContainText(
      answerWords(normal.corrected),
    );
  }
  await answers
    .getByRole("tab", { name: "Independent Checks", exact: true })
    .first()
    .click();
  await expect(
    answers.getByRole("group", { name: "Independent Checks" }).first(),
  ).toBeVisible();

  const application = page.getByRole("region", { name: "Repair application" });
  const approvedTarget = process.env["MEMSCOPE_TEST_APPROVED_TARGET"];
  const verified = process.env["MEMSCOPE_TEST_VERIFIED_TARGET"];
  if (verified) {
    const matching = application.filter({ hasText: "Repair verified" });
    await expect(matching.first()).toBeVisible();
    const checks = matching
      .first()
      .getByRole("region", { name: "Post-application checks" });
    await expect(checks.getByText("Passed", { exact: true })).toHaveCount(3);
    await expect(checks).not.toContainText("missing");
  } else if (approvedTarget) {
    await expect(
      application.getByText("Approved to apply").first(),
    ).toBeVisible();
    await expect(application.getByText(approvedTarget)).toHaveCount(0);
  } else {
    await expect(application).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: "Approve and apply" }),
    ).toHaveCount(0);
  }
  await expect(application.getByRole("button")).toHaveCount(0);

  await page.setViewportSize({ width: 390, height: 760 });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(391);
  await page.reload();
  await expect(patch).toBeVisible();
  const anonymous = await playwright.request.newContext();
  try {
    const response = await anonymous.get(
      `${baseUrl}/v1/findings/${finding}/experiments`,
    );
    expect(response.status()).toBe(401);
  } finally {
    await anonymous.dispose();
  }
});

// Compare visible answer wording without depending on the presentation of Markdown delimiters.
function answerWords(text: string) {
  return (
    text
      .trimStart()
      .replace(/^(?:>\s*|[-*+]\s+|#+\s+|\d+\.\s+)/, "")
      .replace(/[*_`]/g, "")
      .split("\n")[0]
      ?.slice(0, 60) ?? ""
  );
}

test("keeps approval and fresh results with their own comparison when edits match", async ({
  page,
}) => {
  const { baseUrl } = credentials();
  const id = crypto.randomUUID();
  const selection = `${id}/1`;
  const reference = { id: crypto.randomUUID(), revision: "1" };
  const finding = {
    id,
    revision: "1",
    through: "40",
    check_id: crypto.randomUUID(),
    check: reference,
    check_name: "Memory integrity",
    subject_kind: "mutation",
    subject: { source_id: "contract-source", event_id: crypto.randomUUID() },
    investigation: null,
    has_comparison: true,
    checked_at: "2026-01-01T12:00:00Z",
  };
  await page.route(`**/v1/findings/${selection}`, (route) =>
    route.fulfill({ json: { finding, current: true, explanation: null } }),
  );
  const recovery = {
    original_memory: "The user booked a ticket.",
    replacement_memory: "The user considered a ticket.",
    affected: {
      task: "Did they have a booking?",
      original: [
        "**Yes**",
        "",
        "- Ticket booked",
        "- Destination set",
        "",
        "| Field | Value |",
        "| --- | --- |",
        "| Arrival | `Lyon` |",
        "",
        "[Invalid link](javascript:alert%281%29)",
        "![Remote receipt](https://example.invalid/receipt.png)",
        '<img src="https://example.invalid/hidden.png">',
      ].join("\n"),
      corrected: "No",
    },
    normal: {
      task: "Where did they want to go?",
      original: "Lyon",
      corrected: "Lyon",
    },
  };
  const result = (name: string, expected: string) => ({
    check_id: crypto.randomUUID(),
    check: reference,
    check_name: name,
    explanation: {
      statement: name,
      preset: name === "State" ? "effective_state" : "task_behavior",
      question: { kind: "preset" },
      investigation: null,
      attestation_allowed: false,
      empty_reference_allowed: false,
      fact_supply_verified: false,
    },
    observed:
      name === "State"
        ? { kind: "memory_snapshot", memories: 1 }
        : { kind: "task_result", outcome: "completed" },
    through: "40",
    expected,
    actual: expected,
    gaps: [],
  });
  const arm = (expected: string) => ({
    state: result("State", expected),
    behavior: result("Booking", expected),
    regression: result("Destination", "satisfied"),
    capture_gaps: [],
  });
  const experiment = () => ({
    reference: { id: crypto.randomUUID(), revision: "1" },
    goal: "recovery",
    outcome: "passed",
    control: arm("violated"),
    treatment: arm("satisfied"),
    recovery,
  });
  const verified = {
    target_label: "Travel sandbox",
    expires_at: "1799000000",
    state: "verified",
    recheck: {
      state: "satisfied",
      behavior: "satisfied",
      regression: "satisfied",
      capture_complete: true,
    },
  };
  const partial = {
    target_label: "Second sandbox",
    expires_at: "1799000000",
    state: "partial",
  };
  const approved = {
    target_label: "Isolated target · finding 1 copy",
    expires_at: "1799000000",
    state: "approved",
  };
  const current = experiment();
  const earlier = experiment();
  const queued = experiment();
  const pending = experiment();
  await page.route(`**/v1/findings/${selection}/experiments`, (route) =>
    route.fulfill({
      json: {
        experiments: [
          { ...current, repair_approval: verified },
          { ...earlier, repair_approval: partial },
          { ...queued, repair_approval: approved },
          pending,
        ],
        truncated: false,
      },
    }),
  );
  await page.setViewportSize({ width: 390, height: 760 });
  await page.goto(
    `${baseUrl}/workbench?view=verification&finding=${encodeURIComponent(selection)}`,
  );
  await signIn(page);
  const reports = page.getByRole("article", {
    name: "Verified memory replacement",
  });
  await expect(reports).toHaveCount(1);
  await expect(reports).toHaveAttribute(
    "id",
    `comparison-${current.reference.id}-1`,
  );
  const answer = reports
    .getByRole("region", { name: "Affected task", exact: true })
    .getByRole("definition")
    .first();
  await expect(answer.locator("strong")).toHaveText("Yes");
  await expect(answer.getByRole("listitem")).toHaveText([
    "Ticket booked",
    "Destination set",
  ]);
  await expect(
    answer.getByRole("cell", { name: "Lyon" }).locator("code"),
  ).toHaveText("Lyon");
  await expect(answer.getByText("Image: Remote receipt")).toBeVisible();
  await expect(answer.locator("img, a")).toHaveCount(0);
  const checks = page.getByRole("region", { name: "Post-application checks" });
  await expect(checks.getByText("Passed", { exact: true })).toHaveCount(3);
  await expect(reports).toContainText("Repair verified");
  const prior = page.getByText(/^Earlier comparison/);
  await expect(prior).toHaveCount(3);
  await prior.nth(0).click();
  await prior.nth(1).click();
  await prior.nth(2).click();
  await expect(reports).toHaveCount(4);
  await expect(reports.nth(1)).toContainText("Repair partially applied");
  await expect(reports.nth(1)).toContainText("Keep the target stopped");
  await expect(reports.nth(2)).toContainText("Approved to apply");
  await expect(reports.nth(2)).toContainText("Waiting for the repair worker");
  await expect(reports.nth(2)).not.toContainText("finding 1 copy");
  await expect(
    reports.nth(3).getByRole("region", { name: "Repair decision" }),
  ).toHaveCount(0);
  await expect(checks).toHaveCount(1);
  await expect(reports.nth(1)).not.toContainText("Travel sandbox");
  await expect(reports.nth(3)).not.toContainText("sandbox");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});
