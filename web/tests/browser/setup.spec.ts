import { expect, test } from "@playwright/test";
import { execFile } from "node:child_process";
import { readFile } from "node:fs/promises";
import { delimiter, dirname, resolve } from "node:path";
import { promisify } from "node:util";
import { z } from "zod";
import taskStart from "../../../tests/contracts/task-start-observations.json" with { type: "json" };
import { credentials, signIn } from "./workbench";

test("opens Setup after the SDK connects without submitting a task", async ({
  page,
  request,
}) => {
  const configPath = process.env["MEMSCOPE_TEST_SETUP_CAPTURE"];
  test.skip(!configPath);
  if (!configPath) return;
  const { baseUrl, token } = credentials();
  const { execution } = z
    .object({
      execution: z.object({ id: z.string(), ingest_token: z.string() }),
    })
    .parse(JSON.parse(await readFile(configPath, "utf8")));

  await page.goto(`${baseUrl}/setup`);
  await signIn(page);
  // This Journal is healthy and already contains a local snapshot import.
  await expect(page).toHaveURL(`${baseUrl}/setup/connect`);
  await expect(
    page.getByRole("heading", { name: "Connect the SDK" }),
  ).toBeVisible();
  await page.reload();
  await expect(page.getByText("Waiting for the SDK to connect")).toBeVisible();
  await expect(
    page.getByText("For Python, run this", { exact: false }),
  ).toBeVisible();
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

  const connection = `${baseUrl}/v1/sources/${execution.id}/connection`;
  for (const [url, credential] of [
    [connection, token],
    [`${baseUrl}/v1/sources/wrong-source/connection`, execution.ingest_token],
  ] as const) {
    const denied = await request.post(url, {
      headers: { Authorization: `Bearer ${credential}` },
    });
    expect(denied.status()).toBe(401);
  }
  await page.getByRole("button", { name: "Check SDK connection" }).click();
  await expect(page.getByText("Waiting for the SDK to connect")).toBeVisible();

  const headers = { Authorization: `Bearer ${token}` };
  const observationsUrl = `${baseUrl}/v1/events?include_runs=true`;
  const before: unknown = await (
    await request.get(observationsUrl, { headers })
  ).json();
  const repository = resolve("..");
  const version = (
    await readFile(resolve(repository, ".python-version"), "utf8")
  ).trim();
  await promisify(execFile)(
    "uv",
    [
      "run",
      "--no-project",
      "--no-env-file",
      "--python",
      version,
      "python",
      "-m",
      "cases.queries.setup",
      "connect",
    ],
    {
      cwd: dirname(configPath),
      env: {
        ...process.env,
        PYTHONPATH: [
          resolve(repository, "tests/integration/journal"),
          resolve(repository, "python/sdk/src"),
        ].join(delimiter),
      },
      timeout: 10_000,
    },
  );
  await expect(page).toHaveURL(`${baseUrl}/setup`);
  await expect(page.getByText("SDK connection verified")).toBeVisible();
  await expect(
    page.getByText("Connection confirmed", { exact: true }),
  ).toHaveCount(1);
  await expect(
    page.getByText("Connection unconfirmed", { exact: true }),
  ).toHaveCount(1);
  expect(
    await (await request.get(observationsUrl, { headers })).json(),
  ).toEqual(before);

  const response = await request.post(`${baseUrl}/v1/events`, {
    headers: { Authorization: `Bearer ${execution.ingest_token}` },
    data: taskStart,
  });
  expect(response.ok()).toBe(true);
  await expect(page).toHaveURL(`${baseUrl}/setup`);
  await expect(
    page.getByRole("heading", { name: "Diagnostics" }),
  ).toBeVisible();
  await expect(page.getByText("Task started", { exact: true })).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Connect the SDK" }),
  ).toHaveCount(0);

  await page.goto(`${baseUrl}/setup/connect`);
  await expect(page).toHaveURL(`${baseUrl}/setup`);
  await expect(
    page.getByRole("heading", { name: "Diagnostics" }),
  ).toBeVisible();
});
