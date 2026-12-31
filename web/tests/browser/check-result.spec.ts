import { expect, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { z } from "zod";
import observations from "../../../tests/contracts/run-observations.json" with { type: "json" };
import {
  checkRegistration,
  checkResult,
} from "../../src/journal/evidence/check";
import { runEvidence } from "../../src/journal/evidence/run";
import { dailyChecks } from "../../src/journal/overview";
import {
  chooseOption,
  completionDefinition,
  credentials,
  eventFixture,
  execution,
  inspector,
  signIn,
  source,
  url,
} from "./workbench";

const checkId = "d0fe6e91-4479-46b9-899e-a4add34e0ac5";
const approvalId = "4ff8a493-ae9a-4bad-a43f-d334f8af6509";
const through = "9007199254740993";

test("opens a stored check and follows the exact observed task result", async ({
  page,
}) => {
  const subject = eventFixture.parse(
    observations.events.find((event) => event.payload.kind === "task_result"),
  );
  let permitted = true;
  let undecided = false;
  await page.route(`**/v1/checks/${checkId}`, (route) =>
    permitted
      ? route.fulfill({
          json: {
            check_id: checkId,
            check: { id: approvalId, revision: "1" },
            check_name: "expected_task_outcome",
            method: undecided ? "independent_review" : "local",
            method_version: 1,
            subject: { source_id: execution, event_id: subject.event_id },
            through,
            outcome: undecided ? "inconclusive" : "violated",
            requirements: undecided ? [null] : [false],
            input: null,
            gaps: undecided
              ? ["The independent review could not decide the check."]
              : [],
            checked_at: "2026-01-01T00:00:00Z",
          },
        })
      : route.fulfill({ status: 403 }),
  );
  await page.route(`**/v1/checks/approvals/${approvalId}/1`, (route) =>
    route.fulfill({
      json: completionDefinition,
    }),
  );

  await page.goto(url("check", checkId));
  await signIn(page);

  const detail = inspector(page);
  await expect(detail.getByRole("heading", { name: "Violated" })).toBeVisible();
  await expect(detail.getByText(completionDefinition.statement)).toBeVisible();
  await expect(detail.getByText(through)).toHaveCount(0);
  await expect(detail.getByText("Check history", { exact: true })).toHaveCount(
    0,
  );
  await expect(
    detail.getByRole("button", { name: "Copy evidence link" }),
  ).toHaveCount(0);
  expect(new URL(page.url()).searchParams.get("id")).toBe(checkId);
  const openSubject = detail.getByRole("link", {
    name: "Open observed event",
  });
  const target = new URL(
    (await openSubject.getAttribute("href")) ?? "",
    page.url(),
  );
  expect(target.searchParams.get("id")).toBe(subject.event_id);
  expect(target.searchParams.get("source")).toBe(execution);
  expect(target.searchParams.get("through")).toBe(through);
  await openSubject.click();
  await expect(
    detail.getByRole("heading", { name: "Task result recorded" }),
  ).toBeVisible();
  await expect(
    detail.getByRole("button", { name: "Check this task result" }),
  ).toHaveCount(0);
  const checkedRun = detail.getByRole("link", {
    name: "Open run at saved position",
  });
  await expect(checkedRun).toHaveAttribute(
    "href",
    new RegExp(`through=${through}$`),
  );

  await page.goBack();
  await expect(detail.getByRole("heading", { name: "Violated" })).toBeVisible();
  await page.reload();
  await expect(detail.getByRole("heading", { name: "Violated" })).toBeVisible();

  undecided = true;
  await page.reload();
  await expect(
    detail.getByRole("heading", { name: "Inconclusive", exact: true }),
  ).toBeVisible();
  await expect(
    detail.getByRole("heading", { name: "Review Undecided" }),
  ).toBeVisible();
  await expect(
    detail.getByText("The independent review could not decide the check."),
  ).toBeVisible();

  permitted = false;
  await page.reload();
  await expect(detail.getByRole("alert")).toHaveText(
    "This evidence is outside your access.",
  );
  await expect(detail.getByText(completionDefinition.statement)).toHaveCount(0);
  await expect(
    detail.getByRole("button", { name: "Copy evidence link" }),
  ).toHaveCount(0);
});

test("reads a persisted check through the authorized browser session", async ({
  page,
}) => {
  const id = process.env["MEMSCOPE_TEST_CHECK"];
  if (!id) {
    test.skip();
    return;
  }
  const checkRead = page.waitForResponse(
    (response) => new URL(response.url()).pathname === `/v1/checks/${id}`,
  );
  await page.goto(url("check", id));
  await signIn(page);
  const { through: position, subject } = checkResult.parse(
    await (await checkRead).json(),
  );
  const detail = inspector(page);
  await expect(
    detail.getByRole("heading", { name: "Satisfied" }),
  ).toBeVisible();
  await expect(detail.getByText("Finishes", { exact: true })).toBeVisible();
  await detail.getByRole("link", { name: "Open observed event" }).click();
  await expect(
    detail.getByRole("heading", { name: "Task result recorded" }),
  ).toBeVisible();
  const runRead = page.waitForResponse((response) =>
    new URL(response.url()).pathname.startsWith("/v1/runs/"),
  );
  await detail
    .getByRole("link", { name: "Open run at saved position" })
    .click();
  const response = await runRead;
  expect(new URL(response.url()).searchParams.get("through")).toBe(position);
  const run = runEvidence.parse(await response.json());
  expect(run.coverage.through).toBe(position);
  expect(run.source_id).toBe(subject.source_id);
  expect(run.result?.event_id).toBe(subject.event_id);
  await expect(
    detail.getByRole("heading", { name: "Recorded run" }),
  ).toBeVisible();
  await expect(
    detail.getByText("Viewing this run at a saved point."),
  ).toBeVisible();
  expect(new URL(page.url()).searchParams.get("through")).toBe(position);
  await page.goBack();
  await page.goBack();
  await expect(
    detail.getByRole("heading", { name: "Satisfied" }),
  ).toBeVisible();
  await page.reload();
  await expect(
    detail.getByRole("heading", { name: "Satisfied" }),
  ).toBeVisible();
  await detail.getByRole("link", { name: "Open observed event" }).click();
  await page.reload();
  await expect(
    detail.getByRole("link", { name: "Open run at saved position" }),
  ).toBeVisible();
});

test("opens a persisted check from the Overview chart", async ({ page }) => {
  if (!process.env["MEMSCOPE_TEST_CHECK"]) {
    test.skip();
    return;
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(credentials().baseUrl);
  await signIn(page);
  const chart = page.getByRole("region", { name: "Outcome", exact: true });
  const columns = chart.getByRole("group", { name: "Check outcomes by day" });
  await expect(columns.getByRole("button")).toHaveCount(7);
  const mark = chart.locator(".chart-bar").last();
  const legend = chart.getByRole("list", { name: "Daily values" });
  await mark.hover();
  await expect(mark).toHaveAttribute("data-highlight", "true");
  await expect(
    chart.locator('.chart-bar[data-dimmed="true"]').first(),
  ).toHaveCSS("opacity", "0.2");
  await expect(legend.getByRole("listitem")).toHaveCount(3);
  await expect(legend.locator('li[data-dimmed="true"]')).toHaveCount(2);
  await chart.getByRole("heading", { name: "Outcome", exact: true }).hover();
  await expect(legend.locator('li[data-dimmed="true"]')).toHaveCount(0);
  await chooseOption(page.getByLabel("Activity date range"), "Last 30 days");
  await expect(columns.getByRole("button")).toHaveCount(30);
  const day = columns.getByRole("button").last();
  await columns.getByRole("button").first().focus();
  await page.keyboard.press("End");
  await expect(day).toBeFocused();
  const usage = page.getByRole("region", { name: "Usage", exact: true });
  const usageBefore = await usage.boundingBox();
  const detailRead = page.waitForResponse(
    (response) => new URL(response.url()).pathname === "/v1/overview/checks",
  );
  await page.keyboard.press("Enter");
  await expect(day).toHaveAttribute("aria-expanded", "true");
  const { checks } = dailyChecks.parse(await (await detailRead).json());
  const first = checks[0];
  if (!first) throw new Error("The recorded check day is empty");
  const log = page.getByRole("region", { name: /^Checks on / });
  const row = log.locator(`a[href*="id=${first.id}"]`);
  await expect(row).toBeVisible();
  await expect(log.getByRole("list", { name: "Recorded checks" })).toHaveCSS(
    "scrollbar-width",
    "none",
  );
  const [chartBounds, usageBounds, logBounds] = await Promise.all([
    chart.boundingBox(),
    usage.boundingBox(),
    log.boundingBox(),
  ]);
  if (!chartBounds || !usageBounds || !logBounds)
    throw new Error("The charts or daily check list are missing");
  expect(usageBounds.height).toBe(usageBefore?.height);
  expect(logBounds.x).toBe(chartBounds.x);
  expect(logBounds.x + logBounds.width).toBe(usageBounds.x + usageBounds.width);
  expect(logBounds.y).toBeGreaterThanOrEqual(
    Math.max(
      chartBounds.y + chartBounds.height,
      usageBounds.y + usageBounds.height,
    ),
  );
  await log.getByRole("button", { name: "Close daily checks" }).click();
  await expect(log).toHaveCount(0);
  await expect(day).toBeFocused();
  await day.press("Enter");
  await page.setViewportSize({ width: 390, height: 820 });
  await expect(row).toBeVisible();
  await row.click();
  await expect(
    inspector(page).getByRole("heading", { name: first.outcome, exact: false }),
  ).toBeVisible();
  await page.setViewportSize({ width: 390, height: 820 });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});

test("runs an approved reference from an observed task", async ({ page }) => {
  const event = process.env["MEMSCOPE_TEST_RUN_CHECK"];
  test.skip(!event);
  const worker = process.env["MEMSCOPE_WORKER"];
  const databaseUrl = process.env["DATABASE_URL"];
  if (!worker || !databaseUrl)
    throw new Error("The review control needs its disposable Journal");
  await page.goto(url("event", event, execution));
  await signIn(page);
  await inspector(page)
    .getByRole("button", { name: "Check this task result" })
    .click();
  const sheet = page.getByRole("dialog", { name: "Check this task result" });
  await chooseOption(
    sheet.getByRole("combobox", { name: "Check" }),
    "Task behavior",
  );
  await sheet
    .getByLabel("Reference", { exact: true })
    .fill("First line.\nSecond line.");
  await sheet.getByRole("button", { name: "Add another reference" }).click();
  await sheet
    .getByLabel("Reference 2", { exact: true })
    .fill("The text ends with Second line.");
  const submission = page.waitForResponse(
    (response) =>
      response.url().endsWith("/v1/checks") &&
      response.request().method() === "POST",
  );
  await sheet.getByRole("button", { name: "Approve reference & run" }).click();
  const { job_id } = checkRegistration.parse(await (await submission).json());
  if (!job_id)
    throw new Error("The semantic control did not register a review job");
  await expect(
    sheet.getByText("Registered. Awaiting independent review."),
  ).toBeVisible();
  await expect(
    sheet
      .getByRole("region", { name: "Check evidence preview" })
      .getByText("First line. Second line."),
  ).toBeVisible();
  await expect(
    sheet
      .getByRole("listitem")
      .filter({ hasText: /^First line[.]\s+Second line[.]$/ }),
  ).toBeVisible();
  await expect(
    sheet.getByText("The text ends with Second line.", { exact: true }),
  ).toBeVisible();
  await sheet.getByRole("button", { name: "Close Run check" }).click();
  await page.getByRole("link", { name: "Overview", exact: true }).click();
  await page.getByRole("link", { name: /Checks Waiting/ }).click();
  const queue = page.getByRole("list", { name: "Outstanding checks" });
  const current = queue
    .getByRole("listitem")
    .filter({ hasText: "Task behavior" })
    .filter({ has: page.locator(`a[href*="${event ?? ""}"]`) });
  await expect(current).toContainText("Pending");
  await current.getByRole("button", { name: "Inspect evidence" }).click();
  const review = page.getByRole("dialog", { name: "Review check" });
  await expect(
    review.getByText("Registered. Awaiting independent review."),
  ).toBeVisible();
  await expect(
    review.getByRole("button", { name: "Run check", exact: true }),
  ).toHaveCount(0);
  await expect(
    review.getByText("The text ends with Second line.", { exact: true }),
  ).toBeVisible();
  await expect(review.getByText("Your assessment")).toHaveCount(0);
  const options = {
    env: { DATABASE_URL: databaseUrl },
    encoding: "utf8",
    timeout: 8000,
  } as const;
  const pending = execFileSync(worker, [], {
    ...options,
    input: JSON.stringify({
      service: "check",
      request: { method: "pending", params: job_id },
    }),
  });
  const { request_sha256 } = z
    .object({ request_sha256: z.string() })
    .parse(JSON.parse(pending));
  // The recorded answer matches the approved text. A pass must wake the
  // open sheet even though it creates no Finding.
  const reviewed = execFileSync(worker, [], {
    ...options,
    input: JSON.stringify({
      service: "check",
      request: {
        method: "verify",
        params: {
          job_id,
          decision: {
            request_sha256,
            decisions: [
              {
                holds: true,
                witnesses: [0],
                basis:
                  "The observed answer matches the approved two-line text.",
              },
            ],
          },
        },
      },
    }),
  });
  const result = checkResult.parse(JSON.parse(reviewed));
  expect(result.outcome).toBe("satisfied");
  const resultLink = review.getByRole("link", { name: "Open check result" });
  await expect(resultLink).toBeVisible();
  await expect(resultLink).toHaveAttribute("href", new RegExp(result.check_id));
  await review.getByRole("button", { name: "Close Run check" }).click();
  await expect(current).toHaveCount(0);
  await page.goto(url("event", event, execution));
  await inspector(page)
    .getByRole("button", { name: "Check this task result" })
    .click();
  await chooseOption(
    sheet.getByRole("combobox", { name: "Check" }),
    "Task behavior",
  );
  await expect(
    sheet.getByText("Approved reference", { exact: true }),
  ).toBeVisible();
  await expect(
    sheet.getByRole("link", { name: "Open check result" }),
  ).toBeVisible();
});

test("checks an approved state snapshot", async ({ page }) => {
  const event = process.env["MEMSCOPE_TEST_SNAPSHOT"];
  test.skip(!event);
  await page.goto(url("event", event, source));
  await signIn(page);
  const detail = inspector(page);
  await expect(
    detail.getByText("2 recorded memories in this snapshot"),
  ).toBeVisible();
  await expect(
    detail.getByRole("link", { name: "Open task entry" }),
  ).toBeVisible();
  await detail.getByRole("button", { name: "Check this snapshot" }).click();
  const sheet = page.getByRole("dialog", { name: "Check this snapshot" });
  await expect(
    sheet.getByRole("link", { name: "Open check result" }),
  ).toBeVisible();
});
