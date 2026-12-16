import { expect, test } from "@playwright/test";
import { credentials, inspector, signIn } from "./workbench";

test("opens a persisted comparison from home with the actual checks and gaps", async ({
  page,
}) => {
  const finding = process.env["MEMSCOPE_TEST_COMPARISON"];
  test.skip(!finding);

  await page.goto(credentials().baseUrl);
  await signIn(page);
  await expect(page.getByText("Open known reference")).toHaveCount(0);
  const inbox = page.getByRole("region", { name: "Findings" });
  const table = inbox.getByRole("table", { name: "Confirmed findings" });
  await expect(table.getByRole("columnheader", { name: "Rule" })).toBeVisible();
  const filter = inbox.getByLabel("Search findings");
  await filter.fill("unmatched title");
  await expect(inbox.getByRole("status")).toHaveText(
    "No listed findings match these filters.",
  );
  await filter.fill("stored memory");
  await expect(table.getByRole("row")).toHaveCount(2);
  await inbox
    .getByLabel("Filter by rule")
    .selectOption({ label: "Effective state" });
  await inbox.getByRole("link", { name: "View comparison" }).click();
  await expect(
    page.getByRole("region", { name: "Experiment verification" }),
  ).toBeVisible();
  expect(new URL(page.url()).searchParams.get("finding")).toBe(finding);
  await page.goBack();
  await inbox
    .getByRole("link", { name: "Stored memory conflicts with a rule" })
    .click();
  const overview = page.getByRole("region", { name: "Finding summary" });
  await overview.getByRole("link", { name: "View comparison" }).click();
  expect(new URL(page.url()).searchParams.get("finding")).toBe(finding);

  const verification = page.getByRole("region", {
    name: "Experiment verification",
  });
  const outcome = verification.getByRole("heading", {
    name: "There is not enough evidence to verify this change",
  });
  await expect(outcome).toBeVisible();
  const checks = verification.getByRole("table", {
    name: "Independent checks",
  });
  const state = checks.getByRole("row").filter({
    has: page.getByRole("rowheader", { name: "Stored memory" }),
  });
  await expect(
    state.getByText("Problem reproduced", { exact: true }),
  ).toBeVisible();
  await expect(state.getByText("Passed", { exact: true })).toBeVisible();
  await state.getByText("Stored memory", { exact: true }).click();
  await expect(
    state.getByRole("paragraph").filter({
      hasText: "Preserve current facts and distinguish historical facts",
    }),
  ).toBeVisible();
  await state.getByText("View approved rule source", { exact: true }).click();
  await expect(state.getByText(/criterion current_state =/)).toBeVisible();
  await state.getByText("Stored memory", { exact: true }).click();
  await expect(
    state.getByText(/Recorded memories in this snapshot/),
  ).toHaveCount(0);
  const task = checks.getByRole("row").filter({
    has: page.getByRole("rowheader", { name: "Original task" }),
  });
  await expect(task.getByText("Passed", { exact: true })).toHaveCount(2);
  await task.getByText("Original task", { exact: true }).click();
  await task.getByText("View approved rule source", { exact: true }).click();
  await expect(task.getByText(/criterion correct_answer =/)).toBeVisible();

  const capture = verification.getByRole("region", { name: "Evidence gaps" });
  await expect(capture.getByText("Evidence still needed")).toBeVisible();
  await expect(
    capture.getByText(
      /Both copies.*did not confirm that recording had finished/,
    ),
  ).toBeVisible();
  await expect(verification.getByText("Arm position")).toHaveCount(0);
  await expect(verification.getByRole("button")).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 760 });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(391);

  await page.reload();
  await expect(outcome).toBeVisible();
  await verification
    .getByRole("link", { name: "See the finding evidence" })
    .click();
  const evidence = page.getByRole("region", { name: "Finding evidence" });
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
  await expect(detail.getByText(/office-history/)).toBeVisible();
  await expect(
    evidence.getByText("Current office: South.", { exact: true }),
  ).toBeVisible();
  await evidence
    .getByRole("link", { name: "View recorded memory", exact: true })
    .click();
  await expect(
    inspector(page).getByText("Current office: South.", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Recorded activity" }),
  ).toHaveCount(0);

  await page.getByRole("link", { name: "Rules", exact: true }).click();
  await expect(detail).toHaveCount(0);
  await expect(
    page.getByRole("heading", { name: "Rules", exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: /^Effective state/ }).click();
  await page.reload();
  const binding = page.getByRole("region", { name: "Binding" });
  await expect(binding.getByText("Selected", { exact: true })).toBeVisible();
  await expect(
    binding.getByText("Memory snapshots", { exact: true }),
  ).toBeVisible();
  const specification = page.getByRole("region", { name: "Specification" });
  await expect(
    specification.getByText(/criterion current_state =/),
  ).toBeVisible();
  await expect(specification.getByText(/rule effective_state/)).toBeVisible();
  await expect(
    binding.getByRole("button", { name: "Test on recorded evidence" }),
  ).toBeVisible();
});

test("reviews the verified edit and recorded answers on a live recovery", async ({
  page,
  playwright,
}) => {
  const finding = process.env["MEMSCOPE_TEST_RECOVERY"] ?? "";
  test.skip(!finding);
  const { baseUrl } = credentials();
  await page.goto(baseUrl);
  await signIn(page);
  const inbox = page.getByRole("region", { name: "Findings" });
  await inbox
    .locator(`a[href*="${finding.split("/")[0] ?? ""}"]`)
    .first()
    .click();
  await page.getByRole("link", { name: "View comparison" }).click();

  const patch = page.getByRole("region", { name: "Memory change" });
  await expect(patch).toHaveCount(1);
  await expect(patch.locator("del")).toContainText("planning");
  await expect(patch.locator("ins")).toContainText("considering");

  const answers = page.getByRole("region", { name: "Affected tasks" });
  await expect(answers.getByText("With the original memory")).toHaveCount(2);
  await expect(answers.getByText("With the replacement")).toHaveCount(2);
  await expect(answers.getByText(/planning a family vacation/)).toBeVisible();
  await expect(
    answers.getByText(/considering a family vacation/),
  ).toBeVisible();
  const normal = answers.getByText("Normal task passed in both copies").first();
  await normal.click();
  await expect(
    answers.getByText(/work milestone of a salary increase/).first(),
  ).toBeVisible();
  await answers
    .getByText("Independent checks", { exact: true })
    .first()
    .click();
  await expect(
    answers.getByRole("table", { name: "Independent checks" }).first(),
  ).toBeVisible();

  const application = page.getByRole("region", { name: "Demo application" });
  const approvedDemo = process.env["MEMSCOPE_TEST_APPROVED_DEMO"];
  if (approvedDemo) {
    await expect(application.getByText(approvedDemo)).toBeVisible();
    await expect(
      application.getByText("Approved for the demo, awaiting application"),
    ).toBeVisible();
  } else {
    await expect(
      application.getByText("Waiting for separate demo approval."),
    ).toBeVisible();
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
