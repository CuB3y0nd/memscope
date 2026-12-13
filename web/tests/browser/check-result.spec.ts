import { expect, test } from "@playwright/test";
import observations from "../../../tests/contracts/run-observations.json" with { type: "json" };
import { checkResult } from "../../src/journal/evidence/check";
import { runEvidence } from "../../src/journal/evidence/run";
import {
  eventFixture,
  execution,
  inspector,
  signIn,
  source,
  url,
} from "./workbench";

const checkId = "d0fe6e91-4479-46b9-899e-a4add34e0ac5";
const ruleId = "4ff8a493-ae9a-4bad-a43f-d334f8af6509";
const through = "9007199254740993";

test("opens a stored check and follows the exact observed task result", async ({
  page,
}) => {
  const subject = eventFixture.parse(
    observations.events.find((event) => event.payload.kind === "task_result"),
  );
  let permitted = true;
  await page.route(`**/v1/checks/${checkId}`, (route) =>
    permitted
      ? route.fulfill({
          json: {
            check_id: checkId,
            rule: { id: ruleId, revision: "1" },
            rule_name: "expected_task_outcome",
            subject: { source_id: execution, event_id: subject.event_id },
            through,
            outcome: "violated",
            requirements: [false],
            input: null,
            gaps: [],
            checked_at: "2026-01-01T00:00:00Z",
          },
        })
      : route.fulfill({ status: 403 }),
  );

  await page.goto(url());
  await signIn(page);
  await page.getByText("Open known reference", { exact: true }).click();
  await page.getByLabel("Reference type").selectOption("check");
  await expect(page.getByLabel("Source", { exact: true })).toHaveCount(0);
  await page.getByLabel("Reference ID").fill(checkId);
  await page.getByRole("button", { name: "Open reference" }).click();

  const detail = inspector(page);
  await expect(detail.getByRole("heading", { name: "Violated" })).toBeVisible();
  await expect(detail.getByText("expected_task_outcome")).toBeVisible();
  await expect(detail.getByText(through)).toBeVisible();
  await expect(detail.getByText("Violated", { exact: true })).toHaveCount(2);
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

  permitted = false;
  await page.reload();
  await expect(detail.getByRole("alert")).toHaveText(
    "This evidence is outside your access.",
  );
  await expect(detail.getByText("expected_task_outcome")).toHaveCount(0);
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
  await expect(detail.getByText("finishes", { exact: true })).toBeVisible();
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
  await expect(detail.getByLabel("Run observation position")).toContainText(
    `Fixed Journal position ${position}.`,
  );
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

test("runs an approved reference from an observed task", async ({ page }) => {
  const event = process.env["MEMSCOPE_TEST_RUN_CHECK"];
  const approver = process.env["MEMSCOPE_TEST_APPROVER"];
  test.skip(!event || !approver);
  await page.goto(url("event", event, execution));
  await signIn(page, approver);
  await inspector(page)
    .getByRole("button", { name: "Run check", exact: true })
    .click();
  const sheet = page.getByRole("dialog", { name: "Run check" });
  await sheet
    .getByLabel("Rule")
    .selectOption({ label: "task_behavior · revision 1" });
  await sheet
    .getByLabel("Reference", { exact: true })
    .fill("First line.\nSecond line.");
  await sheet.getByRole("button", { name: "Add another reference" }).click();
  await sheet.getByLabel("Reference 2", { exact: true }).fill("Another fact.");
  await sheet.getByRole("button", { name: "Approve reference & run" }).click();
  await expect(
    sheet.getByText("Registered. Awaiting independent review."),
  ).toBeVisible();
  await expect(sheet.getByText("First line. Second line.")).toBeVisible();
  await expect(sheet.getByText("Another fact.", { exact: true })).toBeVisible();
  await sheet.getByRole("button", { name: "Close Run check" }).click();
  await inspector(page)
    .getByRole("button", { name: "Run check", exact: true })
    .click();
  await sheet
    .getByLabel("Rule")
    .selectOption({ label: "task_behavior · revision 1" });
  await expect(
    sheet.getByText("Approved reference", { exact: true }),
  ).toBeVisible();
  await expect(
    sheet.getByText("Registered. Awaiting independent review."),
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
  await detail.getByRole("button", { name: "Run check", exact: true }).click();
  const sheet = page.getByRole("dialog", { name: "Run check" });
  await expect(
    sheet.getByRole("link", { name: "Open check result" }),
  ).toBeVisible();
});
