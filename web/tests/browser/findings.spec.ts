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
  const observedEvent = overview.getByRole("link", {
    name: "Open observed event",
  });
  const eventLink = await observedEvent.getAttribute("href");
  await overview.getByRole("link", { name: "Open check result" }).click();
  const detail = inspector(page);
  await expect(detail.getByRole("heading", { name: "Violated" })).toBeVisible();
  const checkEvent = detail.getByRole("link", { name: "Open observed event" });
  expect(eventLink).toBe(await checkEvent.getAttribute("href"));
  expect(
    new URL(eventLink ?? "", page.url()).searchParams.get("through"),
  ).toMatch(/^[1-9][0-9]*$/);
  await observedEvent.click();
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
