import { expect, test } from "@playwright/test";
import { operations } from "../../src/journal/operations";
import { credentials, signIn, enableChangeNotice } from "./workbench";

test("reviews the operator budget and saves a nonspending deadline with CSRF", async ({
  page,
  request,
}) => {
  const path = credentials().baseUrl;
  const url = `${path}/v1/operations`;
  expect((await request.get(url)).status()).toBe(401);
  await page.goto(`${path}/setup`);
  await signIn(page);
  const panel = page.getByRole("region", { name: "Operations" });
  const status = panel.getByRole("status");
  await expect(status).toHaveText(
    "Credit spending off · Unpriced calls off · Deadline 180 seconds",
  );
  await expect(panel).toContainText("No usage recorded yet.");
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
  const edit = panel.getByRole("button", { name: "Edit budget" });
  const save = panel.getByRole("button", { name: "Save budget" });
  const allowed = panel.getByRole("checkbox", {
    name: /Allow spending credits/,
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
  await panel.getByLabel("Analyst model").selectOption("account-test-model");
  const effort = panel.getByLabel("Analyst reasoning");
  await expect(effort.locator("option")).toHaveText(["Max", "Persistent"]);
  await expect(effort).toHaveValue("max");
  await effort.selectOption("persistent");
  await panel.getByLabel("Analyst model").selectOption("kimi-code/k3.1-pro");
  await expect(effort.locator("option")).toHaveText(["Low", "High", "Max"]);
  await effort.selectOption("max");
  await expect(
    panel
      .getByLabel("Analyst model")
      .getByRole("option", { name: "Kimi K3.1 Pro", exact: true }),
  ).toBeAttached();
  await expect(
    panel.getByLabel("Reviewer reasoning").locator("option"),
  ).toHaveText(["Low", "Medium", "High"]);
  await save.click();
  await expect(status).toHaveText(
    "Credit spending off · 2 unpriced calls · Deadline 45 seconds",
  );
  await page.reload();
  await expect(status).toHaveText(
    "Credit spending off · 2 unpriced calls · Deadline 45 seconds",
  );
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
  await panel.getByLabel("Analyst model").selectOption("gpt-6.1-terra");
  await save.click();
  await expect(status).toHaveText(
    "Credit spending off · Unpriced calls off · Deadline 180 seconds",
  );
});

test("keeps estimates, receipts and incomplete usage distinct and detects stale budgets", async ({
  page,
}) => {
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
    included_quota: "unknown",
    models: [],
    checks: { pending: "3", oldest_seconds: "8", inconclusive: "2" },
    usage: [
      {
        purpose: "review",
        provider: "codex",
        model: "Recorded model",
        attempts: "8",
        failed: "2",
        incomplete: "1",
        input_tokens: "9007199254740993",
        cached_input_tokens: "0",
        output_tokens: "56",
        elapsed_ms: "11347",
        estimated_credits: "2.12345678",
        charged_credits: null,
      },
      {
        purpose: "investigation",
        provider: "kimi",
        model: "kimi-code/kimi-for-coding",
        attempts: "1",
        failed: "0",
        incomplete: "0",
        input_tokens: "803",
        cached_input_tokens: "0",
        output_tokens: "286",
        elapsed_ms: "7259",
        estimated_credits: null,
        charged_credits: null,
      },
    ],
  };
  await enableChangeNotice(page);
  await page.route("**/v1/operations", (route) =>
    route.fulfill({ json: data }),
  );
  await page.goto(`${baseUrl}/setup`);
  await signIn(page);
  const panel = page.getByRole("region", { name: "Operations" });
  await expect(panel).toContainText("Waiting for a receipt");
  await expect(panel).toContainText("Oldest pending check · 8 seconds");
  await expect(panel).toContainText(
    "0 local · 8 Codex · 1 Kimi · 2 failed or cancelled",
  );
  await panel.getByText("Usage by model and purpose").click();
  await expect(panel.getByText("At least 9,007,199,254,740,993")).toBeVisible();
  await expect(panel.getByText("11.347 s", { exact: true })).toBeVisible();
  await expect(panel.getByText("Unconfirmed", { exact: true })).toBeVisible();
  await expect(panel).toContainText("Reported totals are lower bounds.");
  await expect(panel.getByText("2.12345678")).toBeVisible();
  await expect(panel.getByText("Unknown", { exact: true })).toBeVisible();
  await panel.getByRole("button", { name: "Edit budget" }).click();
  await panel.getByLabel("Deadline in seconds").fill("30");
  data.budget.revision = "2";
  data.budget.deadline_seconds = 120;
  await page.evaluate(() => window.dispatchEvent(new Event("journal-commit")));
  await expect(panel.getByRole("alert")).toContainText("The budget changed");
  await expect(
    panel.getByRole("button", { name: "Save budget" }),
  ).toBeDisabled();
  await panel.getByRole("button", { name: "Cancel" }).click();
  await expect(panel).toContainText("Deadline 120 seconds");
});
