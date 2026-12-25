import { expect, test } from "@playwright/test";
import { execFile } from "node:child_process";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { delimiter, dirname, resolve } from "node:path";
import { promisify } from "node:util";
import { z } from "zod";
import taskStart from "../../../tests/contracts/task-start-observations.json" with { type: "json" };
import runObservations from "../../../tests/contracts/run-observations.json" with { type: "json" };
import { credentials, signIn } from "./workbench";

test("opens Settings after the SDK connects without submitting a task", async ({
  page,
  request,
}) => {
  const configPath = process.env["MEMSCOPE_TEST_SETUP_CAPTURE"];
  test.skip(!configPath);
  if (!configPath) return;
  const { baseUrl, token } = credentials();
  const { execution, sdk } = z
    .object({
      execution: z.object({ id: z.string(), ingest_token: z.string() }),
      sdk: z.object({ token: z.string() }),
    })
    .parse(JSON.parse(await readFile(configPath, "utf8")));

  await page.goto(`${baseUrl}/settings`);
  await signIn(page);
  // Model settings remain available before the first SDK connection.
  await expect(page).toHaveURL(`${baseUrl}/settings`);
  await expect(
    page.getByRole("region", { name: "Models and Budget" }),
  ).toBeVisible();
  await page.goto(`${baseUrl}/settings/connect`);
  await expect(
    page.getByRole("heading", { name: "Connect the SDK" }),
  ).toBeVisible();
  await page.reload();
  await expect(page.getByText("Waiting for the SDK to connect")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Install the SDK" }),
  ).toBeVisible();
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
  const install = "uv add --editable /path/to/memscope/python/sdk";
  await expect(page.locator(".setup-snippet code .token.parameter")).toHaveText(
    "--editable",
  );
  await page.getByRole("button", { name: "Copy install command" }).click();
  await expect
    .poll(() => page.evaluate(() => navigator.clipboard.readText()))
    .toBe(install);
  await page.getByRole("button", { name: "Choose an integration" }).click();
  const integrations = page.getByRole("tablist", {
    name: "Python integrations",
  });
  await expect(
    integrations.getByRole("tab", { name: "Memory only" }),
  ).toHaveAttribute("aria-selected", "true");
  const openAi = integrations.getByRole("tab", { name: "OpenAI Python" });
  await openAi.click();
  const openAiCode = page
    .getByRole("tabpanel", { name: "OpenAI Python" })
    .locator(".setup-snippet code");
  await expect(openAiCode).toContainText("client.chat.completions.create(");
  await expect(openAiCode).toContainText(
    "memory, client = sdk.instrument(memory, OpenAI())",
  );
  await page
    .getByRole("button", { name: "Copy OpenAI Python example" })
    .click();
  await expect
    .poll(() => page.evaluate(() => navigator.clipboard.readText()))
    .toContain("from openai import OpenAI");
  await integrations.getByRole("tab", { name: "OpenAI Agents SDK" }).click();
  const agentsCode = page
    .getByRole("tabpanel", { name: "OpenAI Agents SDK" })
    .locator(".setup-snippet code");
  await expect(agentsCode).toContainText("await Runner.run(");
  const protection = integrations.getByRole("tab", {
    name: "Reply protection",
  });
  const copyProtection = page.getByRole("button", {
    name: "Copy reply protection example",
  });
  await expect(copyProtection).toBeHidden();
  await protection.click();
  await expect(copyProtection).toBeVisible();
  await copyProtection.click();
  await expect
    .poll(() => page.evaluate(() => navigator.clipboard.readText()))
    .toContain("with sdk.context(messages, origins=origins):");
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  expect(copied).toContain("except MemoryUsePaused as pause:");
  expect(copied).toContain("await run_agent(messages)");
  expect(copied).not.toContain("from openai import");
  await integrations.getByRole("tab", { name: "Task hooks" }).click();
  await expect(copyProtection).toBeHidden();
  const toolCall =
    'task.record_tool("lookup_order", arguments=arguments, result=result)';
  await expect(
    page.locator(".setup-snippet code").filter({ hasText: toolCall }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Continue to connection" }).click();
  await expect(
    page.getByRole("heading", { name: "Start your application" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Back to examples" }).click();
  await expect(
    integrations.getByRole("tab", { name: "Task hooks" }),
  ).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("heading", { name: "Diagnostics" })).toHaveCount(
    0,
  );
  await page.setViewportSize({ width: 390, height: 800 });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);

  const connection = `${baseUrl}/v1/sdk/connect`;
  const eventsUrl = `${baseUrl}/v1/events`;
  for (const credential of [token, execution.ingest_token]) {
    const denied = await request.post(connection, {
      headers: { Authorization: `Bearer ${credential}` },
    });
    expect(denied.status()).toBe(401);
  }
  const sdkHeaders = { Authorization: `Bearer ${sdk.token}` };
  expect(
    (
      await request.get(`${baseUrl}/v1/settings`, { headers: sdkHeaders })
    ).status(),
  ).toBe(401);
  expect(
    (
      await request.post(eventsUrl, { headers: sdkHeaders, data: taskStart })
    ).status(),
  ).toBe(401);
  const check = page.getByRole("button", { name: "Check SDK connection" });
  const waiting = page.getByText("Waiting for the SDK to connect");
  await check.scrollIntoViewIfNeeded();
  const position = await waiting.boundingBox();
  let resume = () => {};
  const hold = new Promise<void>((resolve) => {
    resume = resolve;
  });
  await page.route(
    `${baseUrl}/v1/settings`,
    async (route) => {
      await hold;
      await route.continue();
    },
    { times: 1 },
  );
  try {
    await check.click();
    await expect(check).toHaveAttribute("aria-busy", "true");
    expect(await waiting.boundingBox()).toEqual(position);
  } finally {
    resume();
  }
  await expect(check).toHaveAttribute("aria-busy", "false");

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
      "cases.workbench.setup",
      "connect",
    ],
    {
      cwd: dirname(configPath),
      env: {
        ...process.env,
        PYTHONPATH: [
          resolve(repository, "tests/integration/journal"),
          resolve(repository, "python/sdk/src"),
          resolve(repository, "python/runner/src"),
          repository,
        ].join(delimiter),
      },
      timeout: 10_000,
    },
  );
  await expect(page).toHaveURL(`${baseUrl}/settings`);
  await expect(
    page.getByRole("region", { name: "SDK Connection" }),
  ).toBeVisible();
  await expect(
    page.getByText("Connection confirmed", { exact: true }),
  ).toHaveCount(1);
  await expect(
    page.getByText("No connection yet", { exact: true }),
  ).toHaveCount(1);
  expect(
    await (await request.get(observationsUrl, { headers })).json(),
  ).toEqual(before);

  const grant = await request.post(connection, { headers: sdkHeaders });
  expect(grant.ok()).toBe(true);
  expect(grant.headers()["cache-control"]).toBe("no-store");
  const scoped = z
    .object({
      backend: z.null(),
      execution: z.object({
        source: z.object({ id: z.string(), ingest_token: z.string() }),
        capture: z.object({
          input: z.literal(false),
          output: z.literal(false),
          request: z.literal(false),
        }),
      }),
    })
    .parse(await grant.json());
  expect(scoped.execution.source.id).toBe(execution.id);
  expect(scoped.execution.source.ingest_token === execution.ingest_token).toBe(
    true,
  );

  const ingest = {
    Authorization: `Bearer ${scoped.execution.source.ingest_token}`,
  };
  for (const denied of [
    taskStart,
    { schema_version: 1, events: [runObservations.events[0]] },
    { schema_version: 1, events: [runObservations.events[1]] },
    {
      schema_version: 1,
      events: [],
      contents: [
        {
          kind: "chunk",
          event_id: "2637fbb8-f067-4f22-88b8-f3f88b7a8a3e",
          field: "tool_output",
          index: 0,
          text: "Content blocked by policy",
        },
      ],
    },
  ]) {
    expect(
      (
        await request.post(eventsUrl, { headers: ingest, data: denied })
      ).status(),
    ).toBe(401);
  }
  const permitted = taskStart.events.filter(
    ({ payload }) => payload.input.status === "not_captured",
  );
  const response = await request.post(eventsUrl, {
    headers: ingest,
    data: { ...taskStart, events: permitted },
  });
  expect(response.ok()).toBe(true);
  await expect(page).toHaveURL(`${baseUrl}/settings`);
  await expect(
    page.getByRole("heading", { name: "Diagnostics" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "SDK Examples", exact: true }).click();
  const examples = page.getByRole("dialog", { name: "SDK Examples" });
  await examples.getByRole("tab", { name: "OpenAI Agents SDK" }).click();
  await expect(agentsCode).toContainText("await Runner.run(");
  await protection.click();
  await expect(copyProtection).toBeVisible();
  await examples.getByRole("button", { name: "Close SDK Examples" }).click();
  await expect(page.getByText("Latest Journal entry")).toHaveCount(0);
  await expect(
    page.getByRole("heading", { name: "Connect the SDK" }),
  ).toHaveCount(0);

  await page.goto(`${baseUrl}/settings/connect`);
  await expect(page).toHaveURL(`${baseUrl}/settings`);
  await expect(
    page.getByRole("heading", { name: "Diagnostics" }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Open navigation menu" }).click();
  await page.getByRole("link", { name: "Traces", exact: true }).click();
  const tasks = page.getByRole("region", { name: "Recorded tasks" });
  await expect(tasks).toBeVisible();
  const start = permitted[0];
  if (!start) throw new Error("Fixture is missing an allowed task start");
  await expect(tasks.locator(`a[href*="${start.run_id}"]`)).toBeVisible();
  const runId = randomUUID();
  const newTask = tasks.getByRole("listitem").filter({
    has: page.locator(`a[href*="${runId}"]`),
  });
  await expect(newTask).toHaveCount(0);
  const appended = await request.post(eventsUrl, {
    headers: ingest,
    data: {
      schema_version: 1,
      events: [
        { ...start, event_id: randomUUID(), run_id: runId },
        {
          ...start,
          event_id: randomUUID(),
          run_id: runId,
          payload: { kind: "task_result", outcome: "completed" },
        },
      ],
    },
  });
  expect(appended.ok()).toBe(true);
  await expect(
    newTask.getByRole("link", { name: "Captured task" }),
  ).toBeVisible();
  await expect(newTask).toContainText("completed");
});
