import { expect, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { z } from "zod";
import { credentials, signIn } from "./workbench";

test("a published memory review updates in place and disappears on withdrawal", async ({
  page,
}) => {
  const file = process.env["MEMSCOPE_TEST_REVIEW"];
  if (!file) {
    test.skip();
    return;
  }
  const cli = process.env["MEMSCOPE_CLI"];
  const database = process.env["DATABASE_URL"];
  if (!cli || !database) throw new Error("A disposable Journal is required");
  const input = readFileSync(file, "utf8");
  const full = z
    .object({
      source_digest: z.string(),
      evidence: z.looseObject({ title: z.string() }),
    })
    .parse(JSON.parse(input));
  const owner = {
    env: { DATABASE_URL: database },
    encoding: "utf8",
    timeout: 10000,
  } as const;
  const publish = (document: string) =>
    execFileSync(cli, ["review", "publish", "-"], {
      ...owner,
      input: document,
    }).trim();
  const id = publish(
    JSON.stringify({
      ...full,
      evidence: { ...full.evidence, comparison: null },
    }),
  );
  await page.goto(credentials().baseUrl);
  await signIn(page);
  await expect(
    page.getByRole("link", { name: new RegExp(full.evidence.title) }),
  ).toContainText("No comparison published");
  await page
    .getByRole("link", { name: new RegExp(full.evidence.title) })
    .click();
  await expect(page).toHaveURL(new RegExp(`review=${id}`));
  await expect(
    page.getByRole("heading", { name: "No comparison published" }),
  ).toBeVisible();
  await expect(page.getByRole("tablist")).toHaveCount(0);
  expect(publish(input)).toBe(id);
  await expect(
    page.getByRole("heading", { name: "Correction verified in isolation" }),
  ).toBeVisible();
  await expect(page.getByText("Agent answer", { exact: true })).toHaveCount(2);
  const original = page.getByRole("article").first();
  await expect(
    original.getByText("Memory sent to the model · Rank 1"),
  ).toBeVisible();
  await expect(original.locator("blockquote").first()).toHaveText(
    "I will attend the workshop.",
  );
  await expect(original.locator("mark").first()).toHaveText("will");
  await page.getByRole("tab", { name: "Question 2" }).click();
  await expect(page.getByText("Summarize our conversation.")).toBeVisible();
  await page.setViewportSize({ width: 390, height: 840 });
  await page.getByRole("tab", { name: "Normal task" }).click();
  await expect(page.getByText("The workshop.", { exact: true })).toHaveCount(4);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  // This tab has already rendered the comparison. A second tab starts a
  // first read before withdrawal, but its original response arrives late.
  const late = await page.context().newPage();
  const connected = late.waitForResponse("**/v1/updates");
  await late.goto(credentials().baseUrl);
  await connected;
  await late.route(
    `**/v1/memory-reviews/${id}`,
    async (route) => {
      const response = await route.fetch();
      execFileSync(cli, ["review", "withdraw", id], owner);
      await page.getByRole("alert").waitFor();
      await route.fulfill({ response });
    },
    { times: 1 },
  );
  await late
    .getByRole("link", { name: new RegExp(full.evidence.title) })
    .click();
  await expect(page.getByRole("alert")).toContainText("unavailable");
  await expect(late.getByRole("alert")).toContainText("unavailable");
  await expect(late.getByText(full.evidence.title)).toHaveCount(0);
  await late.close();
  await expect(page.getByText("The workshop.", { exact: true })).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole("alert")).toContainText("unavailable");
  await page.getByRole("link", { name: "All memory reviews" }).click();
  await expect(
    page.getByRole("region", { name: "Findings", exact: true }),
  ).toBeVisible();
  await expect(page.getByText(full.evidence.title)).toHaveCount(0);
});
