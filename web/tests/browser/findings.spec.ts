import { expect, test } from "@playwright/test";
import { credentials, inspector, signIn } from "./workbench";

test("opens a persisted finding and its original independent check", async ({
  page,
}) => {
  test.skip(!process.env["MEMSCOPE_TEST_CHECK"]);
  await page.goto(credentials().baseUrl);
  await signIn(page);
  const inbox = page.getByRole("region", { name: "Findings" });
  await expect(inbox.getByRole("link", { name: "finishes" })).toHaveCount(1);
  await inbox.getByRole("link", { name: "finishes" }).click();

  const overview = page.getByRole("region", { name: "Finding overview" });
  await expect(
    overview.getByRole("heading", { name: "finishes" }),
  ).toBeVisible();
  await expect(overview.getByText("Independent rule violated")).toBeVisible();
  await overview.getByRole("link", { name: "Open check result" }).click();
  const detail = inspector(page);
  await expect(detail.getByRole("heading", { name: "Violated" })).toBeVisible();
  await detail.getByRole("link", { name: "Open observed event" }).click();
  await expect(
    detail.getByRole("heading", { name: "Task result recorded" }),
  ).toBeVisible();
  await page.reload();
  await expect(
    overview.getByRole("heading", { name: "finishes" }),
  ).toBeVisible();
  await expect(
    detail.getByRole("heading", { name: "Task result recorded" }),
  ).toBeVisible();
});
