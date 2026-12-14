import { expect, test } from "@playwright/test";
import { credentials, inspector, signIn } from "./workbench";

test("opens a persisted finding and its original independent check", async ({
  page,
}) => {
  test.skip(!process.env["MEMSCOPE_TEST_CHECK"]);
  await page.goto(credentials().baseUrl);
  await signIn(page);
  const title = "A task result conflicts with a rule";
  const inbox = page.getByRole("region", { name: "Findings" });
  await expect(inbox.getByRole("link", { name: title })).toHaveCount(1);
  await inbox.getByRole("link", { name: title }).click();

  const overview = page.getByRole("region", { name: "Finding overview" });
  await expect(
    overview.getByRole("heading", { name: "Confirmed rule violation" }),
  ).toBeVisible();
  await expect(
    overview.getByText(/require event.payload.outcome/),
  ).toBeVisible();
  await overview.getByRole("link", { name: "Open check result" }).click();
  const detail = inspector(page);
  await expect(detail.getByRole("heading", { name: "Violated" })).toBeVisible();
  const checkEvent = detail.getByRole("link", { name: "Open observed event" });
  const checkSubject = new URL(
    (await checkEvent.getAttribute("href")) ?? "",
    page.url(),
  ).searchParams;
  expect(checkSubject.get("through")).toMatch(/^[1-9][0-9]*$/);

  await overview.getByRole("link", { name: "See the evidence" }).click();
  const evidence = page.getByRole("region", { name: "Finding evidence" });
  const observedEvent = evidence.getByRole("link", {
    name: "Open checked observation",
  });
  const observedSubject = new URL(
    (await observedEvent.getAttribute("href")) ?? "",
    page.url(),
  ).searchParams;
  for (const field of ["kind", "id", "source", "through"]) {
    expect(observedSubject.get(field)).toBe(checkSubject.get(field));
  }
  await observedEvent.click();
  await expect(
    detail.getByRole("heading", { name: "Task result recorded" }),
  ).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: title })).toBeVisible();
  await expect(
    detail.getByRole("heading", { name: "Task result recorded" }),
  ).toBeVisible();
});
