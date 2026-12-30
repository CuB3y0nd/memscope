import { expect, test } from "@playwright/test";
import { findingExperiments } from "../../src/journal/evidence/experiment";
import {
  chooseOption,
  credentials,
  enableChangeNotice,
  inspector,
  signIn,
} from "./workbench";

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
  await expect(
    page.getByRole("region", { name: "Analyst Hypothesis" }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("link", { name: "Published review" }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("link", { name: "View comparison", exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Investigate", exact: true }),
  ).toHaveCount(0);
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

  const patch = page.getByRole("region", { name: "Memory change" });
  await expect(patch).toHaveCount(1);

  const authorized = await page.request.get(
    `${baseUrl}/v1/findings/${finding}/experiments`,
  );
  expect(authorized.ok()).toBe(true);
  const { experiments } = findingExperiments.parse(await authorized.json());
  const comparisons = page.getByRole("tablist", { name: "Comparisons" });
  const selectComparison = async (index: number) => {
    if (experiments.length > 1)
      await comparisons.getByRole("tab").nth(index).click();
  };
  const answers = page.getByRole("region", { name: "Task answers and checks" });
  for (const [index, { reference, recovery }] of experiments.entries()) {
    await selectComparison(index);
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
  const approvedTarget = process.env["MEMSCOPE_TEST_APPROVED_TARGET"];
  const verified = process.env["MEMSCOPE_TEST_VERIFIED_TARGET"];
  const visibleIndex = experiments.findIndex(
    ({ recovery, repair_approval }) =>
      recovery &&
      (verified
        ? repair_approval?.state === "verified"
        : approvedTarget
          ? repair_approval?.state === "approved"
          : true),
  );
  await selectComparison(Math.max(visibleIndex, 0));
  await answers
    .getByRole("tab", { name: "Independent Checks", exact: true })
    .first()
    .click();
  await expect(
    answers.getByRole("group", { name: "Independent Checks" }).first(),
  ).toBeVisible();

  const application = page.getByRole("region", { name: "Repair application" });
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
      page.getByRole("button", { name: "Apply", exact: true }),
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
    route.fulfill({
      json: {
        finding,
        current: true,
        explanation: {
          reason: "Booking reported as completed\nThe user discussed booking.",
          write_excerpt: "booked",
          source_excerpts: [{ slot: 4, text: "considered a ticket" }],
          concerns: [
            {
              headline: "Seat reservation is unconfirmed",
              reason: "The user asked for a seat.",
              write_excerpt: "reserved",
              source_excerpt: { slot: 4, text: "asked for a window seat" },
              evidence_needed: "A reservation confirmation.",
            },
          ],
        },
        repair_attempts: [],
      },
    }),
  );
  const hypothesis =
    "The extractor treated a booking discussion as a completed reservation.";
  await page.route(`**/v1/findings/${selection}/proposal`, (route) =>
    route.fulfill({
      json: {
        through: finding.through,
        hypothesis,
        affected_task: "Did they have a booking?",
        normal_task: "Where did they want to go?",
        prediction: "The answer describes the user's plan.",
        replacement: "The user considered a ticket.",
        citations: [{ origin: { kind: "review" }, start: 0, end: 5 }],
      },
    }),
  );
  const relatedFinding = {
    ...finding,
    id: crypto.randomUUID(),
    check_id: crypto.randomUUID(),
    check_name: "Memory State Evolution",
    summary: "The update dropped an earlier restriction.",
    has_comparison: false,
  };
  await page.route(/\/v1\/findings\?source_id=/, (route) =>
    route.fulfill({
      json: {
        findings: [{ ...finding, summary: null }, relatedFinding],
        truncated: false,
      },
    }),
  );
  const recovery = {
    original_memory: "The user booked a ticket. They reserved a window seat.",
    replacement_memory:
      "The user considered a ticket. They asked for a window seat.",
    edits: [
      { before: "booked", after: "considered", concerns: [0] },
      { before: "reserved", after: "asked for", concerns: [1] },
    ],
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
  const invalidRecheck = {
    ...verified,
    state: "failed",
    recheck: {
      ...verified.recheck,
      state: "inconclusive",
      state_scope_invalid: true,
    },
  };
  let currentApproval = verified;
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
  const pending = {
    ...experiment(),
    outcome: "state_correction_verified",
    control: { ...arm("violated"), behavior: result("Booking", "satisfied") },
    recovery: {
      ...recovery,
      affected: { ...recovery.affected, original: recovery.affected.corrected },
    },
  };
  const offer = {
    target_id: crypto.randomUUID(),
    target_label: "Stopped travel instance",
    declined: false,
  };
  const companion = {
    source_id: "contract-source",
    event_id: crypto.randomUUID(),
  };
  const grouped = {
    ...experiment(),
    recovery: {
      ...recovery,
      related_changes: [
        {
          subject: companion,
          original_memory: "The team confirmed a booking.",
          replacement_memory: "The team discussed a booking.",
        },
      ],
    },
    repair_offer: { ...offer, target_id: crypto.randomUUID() },
  };
  const companionOnly = {
    ...experiment(),
    recovery: {
      ...grouped.recovery,
      replacement_memory: recovery.original_memory,
      edits: undefined,
    },
    repair_approval: verified,
  };
  let publishOffer = false;
  let publishEdits = false;
  let publishCompanionOnly = false;
  await page.route(`**/v1/findings/${selection}/experiments`, (route) =>
    route.fulfill({
      json: {
        experiments: [
          ...(publishCompanionOnly ? [companionOnly] : []),
          { ...current, repair_approval: currentApproval },
          { ...earlier, repair_approval: partial },
          { ...queued, repair_approval: approved },
          publishOffer
            ? {
                ...pending,
                recovery: publishEdits
                  ? pending.recovery
                  : { ...pending.recovery, edits: undefined },
                repair_offer: offer,
              }
            : pending,
          grouped,
        ],
        truncated: false,
      },
    }),
  );
  await page.setViewportSize({ width: 390, height: 760 });
  await enableChangeNotice(page);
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
  await expect(page.locator(".finding-case > section > h2")).toHaveText([
    "Repair Experiment",
    "Memory Trace",
  ]);
  await expect(page.getByText(hypothesis, { exact: true })).toHaveCount(0);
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
  currentApproval = invalidRecheck;
  await page.evaluate(() => window.dispatchEvent(new Event("journal-commit")));
  await expect(checks).toContainText(
    "The fresh memory review did not cite evidence within its approved scope.",
  );
  const pick = (name: string) =>
    page
      .getByRole("tablist", { name: "Comparisons" })
      .getByRole("tab", { name, exact: true })
      .click();
  await pick("Earlier 1");
  await expect(reports).toHaveCount(1);
  await expect(reports).toContainText("Repair partially applied");
  await expect(reports).toContainText("Keep the target stopped");
  await expect(reports).not.toContainText("Travel sandbox");
  await pick("Earlier 2");
  await expect(reports).toContainText("Approved to apply");
  await expect(reports).toContainText("Waiting for the repair worker");
  await expect(reports).not.toContainText("finding 1 copy");
  await pick("Earlier 3");
  const decision = reports.getByRole("region", { name: "Repair decision" });
  await expect(decision).toHaveCount(0);
  await expect(checks).toHaveCount(0);

  publishOffer = true;
  await page.evaluate(() => window.dispatchEvent(new Event("journal-commit")));
  await expect(reports.getByRole("status")).toContainText(
    "Approval needs the verified list of changes",
  );
  await expect(decision).toHaveCount(0);
  publishEdits = true;
  await page.reload();
  await pick("Earlier 3");
  const scope = reports.getByRole("list", { name: "Patch scope" });
  await expect(scope.getByRole("listitem")).toHaveText([
    "Booking reported as completedVerified In This Patch",
    "Seat reservation is unconfirmedWording Verified",
  ]);
  await expect(reports.locator("del")).toHaveText(["booked", "reserved"]);
  await expect(reports.locator("ins")).toHaveText(["considered", "asked for"]);
  await expect(decision.getByRole("heading")).toHaveText(
    "Apply to Agent Memory",
  );
  await expect(decision.getByRole("button")).toHaveText(["Apply", "Decline"]);
  await expect(
    reports.getByText("Target Fault Absent", { exact: true }),
  ).toBeVisible();
  await expect(decision).toContainText(
    "Apply the verified wording to this memory.",
  );
  await decision.getByRole("link", { name: "Review related findings" }).click();
  await expect(
    page
      .getByRole("region", { name: "Other Findings on This Write" })
      .getByRole("link", {
        name: "The update dropped an earlier restriction.",
      }),
  ).toHaveAttribute("href", new RegExp(relatedFinding.id));

  const decisionRoute = `**/v1/experiments/${pending.reference.id}/1/decision`;
  const request = page.waitForRequest((candidate) =>
    candidate
      .url()
      .endsWith(`/v1/experiments/${pending.reference.id}/1/decision`),
  );
  await page.route(decisionRoute, (route) =>
    route.fulfill({ json: pending.reference }),
  );
  await decision.getByRole("button", { name: "Apply", exact: true }).click();
  expect((await request).postDataJSON()).toEqual({
    target_id: offer.target_id,
    decision: "approve",
  });
  await pick("Earlier 4");
  await expect(
    reports.getByRole("heading", { name: "Tested Memory Changes" }),
  ).toBeVisible();
  await expect(
    reports.getByRole("link", { name: "Open Related Memory Write" }),
  ).toHaveAttribute("href", new RegExp(companion.event_id));
  await expect(decision).toContainText("Apply all 2 tested changes together");
  await expect(
    decision.getByRole("button", { name: "Apply", exact: true }),
  ).toHaveCount(1);
  const groupRoute = `/v1/experiments/${grouped.reference.id}/1/decision`;
  await page.route(`**${groupRoute}`, (route) =>
    route.fulfill({ json: grouped.reference }),
  );
  const groupRequest = page.waitForRequest((candidate) =>
    candidate.url().endsWith(groupRoute),
  );
  await decision.getByRole("button", { name: "Apply", exact: true }).click();
  expect((await groupRequest).postDataJSON()).toEqual({
    target_id: grouped.repair_offer.target_id,
    decision: "approve",
  });
  publishCompanionOnly = true;
  await page.reload();
  await expect(
    page.getByRole("region", { name: "Finding summary" }).getByRole("status"),
  ).toHaveText("Related repair verified");
  await expect(reports.locator("del")).toHaveText(["confirmed"]);
  await expect(reports.locator("ins")).toHaveText(["discussed"]);
  await expect(reports).not.toContainText("The user booked a ticket");
  await expect(reports).toContainText(
    "The original memory still has an open finding.",
  );
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});
