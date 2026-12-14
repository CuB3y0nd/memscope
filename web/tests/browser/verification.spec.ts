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
  await expect(
    inbox.getByRole("link", { name: "View comparison" }),
  ).toBeVisible();
  await inbox
    .getByRole("link", { name: "Stored memory conflicts with a rule" })
    .click();
  const overview = page.getByRole("region", { name: "Finding overview" });
  await overview.getByRole("link", { name: "View comparison" }).click();
  expect(new URL(page.url()).searchParams.get("finding")).toBe(finding);

  const verification = page.getByRole("region", {
    name: "Experiment verification",
  });
  const outcome = verification.getByRole("heading", {
    name: "There is not enough evidence to verify this change",
  });
  await expect(outcome).toBeVisible();
  const state = verification.getByRole("region", { name: "Stored memory" });
  await expect(
    state.getByText("Problem reproduced", { exact: true }),
  ).toBeVisible();
  await expect(state.getByText("Met the rule", { exact: true })).toBeVisible();
  await expect(
    state.getByText(/Preserve current facts and distinguish historical facts/),
  ).toBeVisible();
  await expect(
    state.getByText("Recorded memories in this snapshot: 1."),
  ).toHaveCount(2);
  const task = verification.getByRole("region", { name: "Original task" });
  await expect(task.getByText("The task completed.")).toHaveCount(2);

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

  await page.getByRole("link", { name: "Manage rules", exact: true }).click();
  const rules = page.getByRole("region", { name: "Rules" });
  await expect(rules.getByRole("button", { name: "Run check" })).toHaveCount(0);
  await rules.getByText("Effective state", { exact: true }).click();
  await expect(
    rules.getByRole("button", { name: "Test on recorded evidence" }),
  ).toBeVisible();
});
