import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { z } from "zod";
import { overview } from "../../src/journal/overview";
import { operations } from "../../src/journal/operations";
import {
  chooseOption,
  credentials,
  signIn,
  enableChangeNotice,
} from "./workbench";

test("reviews the operator budget and saves a nonspending deadline with CSRF", async ({
  page,
  request,
}) => {
  const path = credentials().baseUrl;
  const url = `${path}/v1/operations`;
  expect((await request.get(url)).status()).toBe(401);
  await page.goto(`${path}/settings`);
  await signIn(page);
  const panel = page.getByRole("region", { name: "Models and Budget" });
  const status = panel.getByRole("status");
  await expect(status).toHaveText("180 seconds");
  await expect(panel.getByText("Pending checks")).toHaveCount(0);
  await expect(page.getByText("Latest Journal entry")).toHaveCount(0);
  const initial = operations.parse(await (await page.request.get(url)).json());
  expect(initial.budget.allow_credits).toBe(false);
  expect(initial.budget.credit_limit).toBe("0");
  expect(initial.budget.unpriced_call_limit).toBe(0);
  expect(initial.budget.analyst).toEqual({
    model: "gpt-6.1-terra",
    reasoning: "medium",
  });
  expect(initial.budget.reviewer).toEqual(initial.budget.analyst);
  const denied = await page.request.post(`${url}/budget`, {
    headers: { Origin: path },
    data: initial.budget,
  });
  expect(denied.status()).toBe(403);

  await page.setViewportSize({ width: 390, height: 760 });
  const edit = panel.getByRole("button", { name: "Edit settings" });
  const save = panel.getByRole("button", { name: "Save settings" });
  const allowed = panel.getByRole("checkbox", {
    name: /Allow spending credits/i,
  });
  const deadline = panel.getByLabel("Deadline in seconds");
  const unpriced = panel.getByLabel("Unpriced call limit");
  await edit.click();
  await expect(allowed).not.toBeChecked();
  await allowed.check();
  const limit = panel.getByLabel(/Credit limit/);
  await expect(limit).toHaveValue("5");
  await expect(save).toBeEnabled();
  await limit.fill("0");
  await expect(save).toBeDisabled();
  await limit.fill("0.1234567");
  await expect(save).toBeDisabled();
  await limit.fill("2.5");
  await expect(save).toBeEnabled();
  await allowed.uncheck();
  await deadline.fill("901");
  await expect(save).toBeDisabled();
  await deadline.fill("45");
  await unpriced.fill("65");
  await expect(save).toBeDisabled();
  await unpriced.fill("2");
  await chooseOption(panel.getByLabel("Analyst model"), "Account test model");
  const effort = panel.getByLabel("Analyst reasoning");
  await expect(effort).toHaveText("Max");
  await effort.click();
  await expect(page.getByRole("option")).toHaveText(["Max", "Persistent"]);
  await page.getByRole("option", { name: "Persistent" }).click();
  await chooseOption(panel.getByLabel("Analyst model"), "Kimi K3.1 Pro");
  await effort.click();
  await expect(page.getByRole("option")).toHaveText(["Low", "High", "Max"]);
  await page.getByRole("option", { name: "Max", exact: true }).click();
  await panel.getByLabel("Reviewer reasoning").click();
  await expect(page.getByRole("option")).toHaveText(["Low", "Medium", "High"]);
  await page.keyboard.press("Escape");
  await save.click();
  await expect(status).toHaveText("45 seconds");
  await page.reload();
  await expect(status).toHaveText("45 seconds");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  const updated = operations.parse(await (await page.request.get(url)).json());
  expect(updated.budget).toMatchObject({
    allow_credits: false,
    credit_limit: "0",
    unpriced_call_limit: 2,
    deadline_seconds: 45,
    analyst: { model: "kimi-code/k3.1-pro", reasoning: "max" },
    reviewer: initial.budget.reviewer,
  });
  expect(updated.budget.revision).not.toBe(initial.budget.revision);
  await edit.click();
  await unpriced.fill("0");
  await deadline.fill("180");
  await chooseOption(panel.getByLabel("Analyst model"), "GPT-6.1 Terra");
  await save.click();
  await expect(status).toHaveText("180 seconds");
});

test("detects stale budgets", async ({ page }) => {
  const { baseUrl } = credentials();
  const data = {
    budget: {
      revision: "1",
      deadline_seconds: 60,
      analyst: { model: "gpt-6.1-terra", reasoning: "medium" },
      reviewer: { model: "gpt-6.1-terra", reasoning: "medium" },
      credit_limit: "0",
      allow_credits: false,
      unpriced_call_limit: 0,
    },
    online: "pending_receipt",
    models: [],
  };
  await enableChangeNotice(page);
  await page.route("**/v1/operations", (route) =>
    route.fulfill({ json: data }),
  );
  await page.goto(`${baseUrl}/settings`);
  await signIn(page);
  const panel = page.getByRole("region", { name: "Models and Budget" });
  await expect(panel).toContainText("Waiting for a receipt");
  await panel.getByRole("button", { name: "Edit settings" }).click();
  await panel.getByLabel("Deadline in seconds").fill("30");
  data.budget.revision = "2";
  data.budget.deadline_seconds = 120;
  await page.evaluate(() => window.dispatchEvent(new Event("journal-commit")));
  await expect(panel.getByRole("alert")).toContainText("The budget changed");
  await expect(
    panel.getByRole("button", { name: "Save settings" }),
  ).toBeDisabled();
  await panel.getByRole("button", { name: "Cancel" }).click();
  await expect(panel).toContainText("120 seconds");
});

test("shows attributable Codex cost and timing on Overview", async ({
  page,
  request,
}) => {
  const capture = process.env["MEMSCOPE_TEST_USAGE_CAPTURE"];
  test.skip(!capture);
  if (!capture) return;
  const { baseUrl } = credentials();
  const { sdk } = z
    .object({ sdk: z.object({ token: z.string() }) })
    .parse(JSON.parse(await readFile(capture, "utf8")));
  const connection = await request.post(`${baseUrl}/v1/sdk/connect`, {
    headers: { Authorization: `Bearer ${sdk.token}` },
  });
  expect(connection.status()).toBe(200);
  let release = () => {};
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(
    /\/v1\/overview\?/,
    async (route) => {
      await held;
      await route.continue();
    },
    { times: 1 },
  );
  await page.goto(baseUrl);
  await signIn(page);
  const panel = page.getByRole("region", { name: "Usage", exact: true });
  try {
    await expect(panel).toHaveAttribute("aria-busy", "true");
    await expect(panel.locator(".chart-loading-plot")).toBeVisible();
    await expect(panel.locator(".chart-plot svg")).toHaveCount(0);
  } finally {
    release();
  }
  await expect(
    panel.getByText("Estimated Codex Credits", { exact: true }),
  ).toBeVisible();
  await expect(panel.getByText("Median Analyst Turn")).toHaveCount(0);
  await expect(panel).toHaveAttribute("aria-busy", "false");
  const query = new URLSearchParams({
    zone: await page.evaluate(
      () => Intl.DateTimeFormat().resolvedOptions().timeZone,
    ),
    days: "7",
  });
  const { usage } = overview.parse(
    await (
      await page.request.get(`${baseUrl}/v1/overview?${query.toString()}`)
    ).json(),
  );
  expect(usage.review.input_tokens).toBe("10002");
  expect(usage.analyst.timed_attempts).toBe("0");
  expect(usage.reference_usd).toBe("0.0093");
  const point = panel.locator('[data-series="review"] .chart-point').last();
  const legend = panel.getByRole("table", { name: "Daily values" });
  await point.hover();
  await expect(legend.getByRole("row")).toHaveCount(3);
  await expect(
    legend.getByRole("columnheader", { name: "Credits" }),
  ).toBeVisible();
  await expect(legend.getByRole("columnheader", { name: "USD" })).toBeVisible();
  await expect(
    legend.locator('tr[data-series="review"]').getByRole("cell"),
  ).toHaveText(["0.2325", "$0.0093"]);
  await expect(
    panel.getByText(/Purchased charge|purchased Credits/),
  ).toHaveCount(0);

  await expect(legend.locator('tr[data-series="analyst"]')).toHaveAttribute(
    "data-dimmed",
    "true",
  );
  await expect(legend.locator('tr[data-dimmed="false"]')).toContainText(
    "Checks & verification",
  );
  await expect(panel.getByText("Reference USD", { exact: true })).toBeVisible();
  await expect(panel.getByRole("button", { name: /USD rate/ })).toHaveCount(0);
  await expect(panel.getByText("≥$0.0093", { exact: true })).toBeVisible();
  await page.reload();
  await expect(panel.getByText("≥$0.0093", { exact: true })).toBeVisible();
  const chart = panel.getByRole("group", { name: "Estimated credits by day" });
  await chart.getByRole("button").last().click();
  await expect(chart.getByRole("button").last()).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await panel.getByRole("button", { name: "Usage Details" }).click();
  const details = page.getByRole("dialog", { name: "Usage Details" });
  await expect(details.getByText("Median Turn", { exact: true })).toHaveCount(
    2,
  );
  await expect(details.getByText("1 min", { exact: true })).toBeVisible();
  await expect(details.getByText("≥10,002", { exact: true })).toBeVisible();
  await expect(details.getByText("Local", { exact: false })).toHaveCount(0);
  await page.keyboard.press("Escape");
  await panel.getByRole("link", { name: "Budget settings" }).click();
  await expect(page).toHaveURL(`${baseUrl}/settings#models-budget`);
  await expect(
    page.getByRole("region", { name: "Models and Budget" }),
  ).toBeVisible();
});
