import { expect, test } from "@playwright/test";
import { credentials, signIn } from "./workbench";

test("opens a persisted comparison with its actual checks and gaps", async ({
  page,
}) => {
  const finding = process.env["MEMSCOPE_TEST_COMPARISON"];
  test.skip(!finding);
  if (!finding) throw new Error("Missing immutable Finding reference");

  const destination = new URL("/workspace", credentials().baseUrl);
  destination.searchParams.set("finding", finding);
  await page.goto(destination.toString());
  await signIn(page);
  await page.getByRole("tab", { name: "Verification" }).click();

  const verification = page.getByRole("region", {
    name: "Experiment verification",
  });
  await expect(
    verification.getByRole("heading", { name: "Comparison inconclusive" }),
  ).toBeVisible();
  const state = verification.getByRole("row", { name: /Native state/ });
  await expect(state.getByText("Violated", { exact: true })).toBeVisible();
  await expect(state.getByText("Satisfied", { exact: true })).toBeVisible();
  const treatment = state.getByRole("cell").nth(1);
  await treatment.getByText("Satisfied", { exact: true }).click();
  await expect(treatment.getByText("effective_state")).toBeVisible();
  await expect(treatment.getByText("Arm position")).toBeVisible();

  const capture = verification.getByRole("row", { name: /Capture/ });
  await capture.getByText("Capture unresolved").first().click();
  await expect(
    capture.getByText("No capture completion report arrived.").first(),
  ).toBeVisible();
  await expect(verification.getByRole("button")).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 760 });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(391);

  await page.reload();
  await expect(
    verification.getByRole("heading", { name: "Comparison inconclusive" }),
  ).toBeVisible();
  await verification
    .getByRole("link", { name: "Open Finding evidence" })
    .click();
  await expect(
    page.getByText("Independent rule violated", { exact: true }),
  ).toBeVisible();
});
