import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { z } from "zod";
import taskStart from "../../../tests/contracts/task-start-observations.json" with { type: "json" };
import { credentials, signIn } from "./workbench";

test("opens Setup automatically when the application first sends evidence", async ({
  page,
  request,
}) => {
  const configPath = process.env["MEMSCOPE_TEST_SETUP_CAPTURE"];
  test.skip(!configPath);
  if (!configPath) return;
  const { baseUrl } = credentials();
  const { execution } = z
    .object({ execution: z.object({ ingest_token: z.string() }) })
    .parse(JSON.parse(await readFile(configPath, "utf8")));

  await page.goto(`${baseUrl}/setup`);
  await signIn(page);
  // This Journal is healthy and already contains a local snapshot import.
  await expect(page).toHaveURL(`${baseUrl}/setup/connect`);
  await expect(
    page.getByRole("heading", { name: "Connect the SDK" }),
  ).toBeVisible();
  await page.reload();
  await expect(page.getByText("Waiting for the first SDK event")).toBeVisible();
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
  const install = "uv add --editable /path/to/memscope/python/sdk";
  const task = [
    "@sdk.task(input=lambda question: question)",
    "def answer(question: str) -> str:",
    "    return application.answer(question)",
  ].join("\n");
  await expect(page.locator(".setup-snippet code .token.parameter")).toHaveText(
    "--editable",
  );
  await expect(
    page
      .locator(".setup-snippet code .token.keyword")
      .getByText("def", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Copy install command" }).click();
  await expect
    .poll(() => page.evaluate(() => navigator.clipboard.readText()))
    .toBe(install);
  await page.getByRole("button", { name: "Copy task handler" }).click();
  await expect
    .poll(() => page.evaluate(() => navigator.clipboard.readText()))
    .toBe(task);
  await expect(page.getByRole("heading", { name: "Diagnostics" })).toHaveCount(
    0,
  );
  await page.setViewportSize({ width: 390, height: 800 });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);

  const response = await request.post(`${baseUrl}/v1/events`, {
    headers: { Authorization: `Bearer ${execution.ingest_token}` },
    data: taskStart,
  });
  expect(response.ok()).toBe(true);
  await expect(page).toHaveURL(`${baseUrl}/setup`);
  await expect(
    page.getByRole("heading", { name: "Diagnostics" }),
  ).toBeVisible();
  await expect(page.getByText("SDK activity recorded")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Connect the SDK" }),
  ).toHaveCount(0);

  await page.goto(`${baseUrl}/setup/connect`);
  await expect(page).toHaveURL(`${baseUrl}/setup`);
  await expect(
    page.getByRole("heading", { name: "Diagnostics" }),
  ).toBeVisible();
});
