import { expect, test, type Page } from "@playwright/test";
import { z } from "zod";
import deletionObservations from "../../../tests/contracts/deletion-observations.json" with { type: "json" };
import extractionObservations from "../../../tests/contracts/extraction-observations.json" with { type: "json" };
import observations from "../../../tests/contracts/observations.json" with { type: "json" };
import runObservations from "../../../tests/contracts/run-observations.json" with { type: "json" };
import authenticatedObservations from "../../../tests/contracts/task-authentication-observations.json" with { type: "json" };
import taskStartObservations from "../../../tests/contracts/task-start-observations.json" with { type: "json" };

const eventFixture = z.object({ event_id: z.uuid() });
const runFixture = z.object({ run_id: z.uuid() });
const source = "contract-source";
const execution = "task-source";

function credentials() {
  const baseUrl = process.env["MEMSCOPE_URL"];
  const token = process.env["MEMSCOPE_READ_TOKEN"];
  if (!baseUrl || !token)
    throw new Error("Run the browser suite with ./scripts/check browser");
  return { baseUrl, token };
}

function url(
  kind?: "memory" | "event" | "run",
  id?: string,
  registeredSource?: string,
) {
  const args = new URLSearchParams({ view: "evidence" });
  if (kind && id) {
    args.set("kind", kind);
    args.set("id", id);
  }
  if (registeredSource) args.set("source", registeredSource);
  return `${credentials().baseUrl}/workspace?${args.toString()}`;
}

async function signIn(page: Page, token = credentials().token) {
  await page.getByLabel("Journal read token").fill(token);
  await page.getByRole("button", { name: "Open Workspace" }).click();
}

function inspector(page: Page) {
  return page.getByRole("complementary", { name: "Evidence Inspector" });
}

test("denies bad access, retains an HttpOnly session after reload, and signs out", async ({
  page,
}) => {
  const first = eventFixture.parse(observations.events[0]);
  await page.goto(url("event", first.event_id, source));
  await signIn(page, "incorrect-local-token");
  await expect(page.getByRole("alert")).toHaveText(
    "The Journal rejected this read token.",
  );
  await expect(inspector(page)).toHaveCount(0);
  await signIn(page);
  await expect(
    inspector(page).getByRole("heading", { name: "Memory write" }),
  ).toBeVisible();
  expect(
    (await page.context().cookies()).some(
      (cookie) => cookie.httpOnly && cookie.sameSite === "Strict",
    ),
  ).toBe(true);
  expect(await page.evaluate(() => sessionStorage.length)).toBe(0);
  expect(await page.evaluate(() => localStorage.length)).toBe(0);

  await page.reload();
  await expect(
    inspector(page).getByText("The deployment uses the west region."),
  ).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(
    page.getByRole("heading", { name: "Open the Workspace" }),
  ).toBeVisible();
  await expect(inspector(page)).toHaveCount(0);
  expect(new URL(page.url()).searchParams.has("id")).toBe(false);
  await page.reload();
  await expect(page.getByLabel("Journal read token")).toBeVisible();
});

test("follows extraction through a confirmed write and back to the operation", async ({
  page,
}) => {
  const operation = eventFixture.parse(extractionObservations.events[0]);
  await page.goto(url("event", operation.event_id, source));
  await signIn(page);
  const detail = inspector(page);
  await expect(
    detail.getByRole("heading", { name: "Extraction inputs" }),
  ).toBeVisible();
  await expect(
    detail.getByRole("heading", { name: "Extraction response" }),
  ).toBeVisible();
  await expect(
    detail
      .locator("pre > code")
      .filter({ hasText: "User kept a notebook in the west locker." }),
  ).toBeVisible();
  await expect(
    detail.locator("pre > code").filter({ hasText: "Notebook moved east." }),
  ).toBeVisible();
  await expect(detail.getByText("Empty.", { exact: true })).toBeVisible();
  await detail.getByRole("link", { name: "Open observed version" }).click();
  await expect(
    detail.getByText("The notebook is in the east locker.", { exact: true }),
  ).toBeVisible();
  await detail.getByRole("link", { name: "Open capture event" }).click();
  await detail.getByRole("link", { name: "Open extraction" }).click();
  await expect(
    detail.getByRole("heading", { name: "Confirmed writes" }),
  ).toBeVisible();
});

test("opens retained versions after deletion and keeps the current state uncertain", async ({
  page,
}) => {
  const write = eventFixture.parse(deletionObservations.events[0]);
  await page.goto(url("event", write.event_id, source));
  await signIn(page);
  const detail = inspector(page);
  await detail.getByRole("link", { name: "Open observed version" }).click();
  await expect(
    detail.getByRole("region", { name: "Current state" }),
  ).toHaveCount(1);
  await detail.getByRole("link", { name: "Open recorded deletion" }).click();
  await expect(
    detail.getByRole("heading", { name: "Retained observed versions" }),
  ).toBeVisible();
  await detail.getByRole("link", { name: "Open observed version" }).click();
  await expect(
    detail
      .getByRole("region", { name: "Current state" })
      .getByText("Unknown.", { exact: true }),
  ).toBeVisible();
  await detail.getByRole("button", { name: "Close Inspector" }).click();
  await expect(detail).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Workspace" })).toBeFocused();
});

test("traces ordered duplicate recall and submitted context to the exact version", async ({
  page,
}) => {
  const run = runFixture.parse(runObservations.events[0]);
  await page.goto(url("run", run.run_id, execution));
  await signIn(page);
  const detail = inspector(page);
  const activity = page.getByRole("region", { name: "Recorded activity" });
  await expect(
    activity.getByRole("cell", { name: "Backend Adapter" }).first(),
  ).toBeVisible();
  await expect(
    activity.getByRole("cell", { name: "Execution Hook" }).first(),
  ).toBeVisible();
  await expect(detail.getByText("Recorded run · Execution Hook")).toBeVisible();
  const coverage = detail.getByLabel("Capture coverage");
  await expect(coverage.getByText("Backend capture")).toBeVisible();
  await expect(coverage.getByText("Execution capture")).toBeVisible();
  await expect(
    coverage.getByText("Capture completeness unverified"),
  ).toHaveCount(2);
  await detail.getByText("Evidence reference", { exact: true }).click();
  await expect(detail.getByText(execution, { exact: true })).toBeVisible();
  const recalled = detail.getByRole("region", { name: "Native recall" });
  const results = recalled.getByRole("list").first();
  await expect(results.getByRole("listitem")).toHaveCount(2);
  await expect(
    results.getByRole("listitem").nth(0).getByText("Position 1"),
  ).toBeVisible();
  await expect(
    results.getByRole("listitem").nth(1).getByText("Version unverified."),
  ).toBeVisible();
  await expect(
    detail.getByRole("group", { name: "Verified recall-to-context relation" }),
  ).toBeVisible();
  await detail.getByRole("link", { name: "Open submitted version" }).click();
  await expect(
    detail.getByRole("heading", { name: "Observed version" }),
  ).toBeVisible();
  await expect(
    detail.getByText("The deployment uses the west region.", { exact: true }),
  ).toBeVisible();
  await expect(
    detail
      .getByRole("region", { name: "Recorded uses" })
      .getByRole("link", { name: "Open submitted context" })
      .first(),
  ).toBeVisible();
});

test("distinguishes failed, cancelled, and unobserved outcomes", async ({
  page,
}) => {
  const start = runFixture.parse(taskStartObservations.events[1]);
  await page.goto(url("run", start.run_id, execution));
  await signIn(page);
  const detail = inspector(page);
  await expect(detail.getByText("Content was not captured.")).toBeVisible();
  await expect(
    detail.getByText("The task outcome was not observed."),
  ).toBeVisible();
  for (const outcome of ["failed", "cancelled"] as const) {
    const fixture = runObservations.events.find(
      (event) =>
        event.payload.kind === "task_result" &&
        event.payload.outcome === outcome,
    );
    const run = runFixture.parse(fixture);
    await page.goto(url("run", run.run_id, execution));
    await expect(detail.getByText(outcome, { exact: true })).toBeVisible();
    const recallStatus =
      outcome === "failed"
        ? "No native recall observation is available for this run."
        : "The backend returned no matches.";
    await expect(detail.getByText(recallStatus, { exact: true })).toBeVisible();
  }
});

test("finds literal text without putting it in a URL and shows live setup state", async ({
  page,
}) => {
  await page.goto(credentials().baseUrl);
  await signIn(page);
  await expect(page.getByRole("link", { name: "Workspace" })).toBeVisible();
  const lookup = page.getByRole("region", { name: "Evidence lookup" });
  await lookup.getByLabel("Search recorded memory").fill(" WEST ");
  const [read] = await Promise.all([
    page.waitForRequest((request) =>
      request.url().endsWith("/v1/memories/search"),
    ),
    lookup.getByRole("button", { name: "Search memory" }).click(),
  ]);
  expect(read.method()).toBe("POST");
  expect(read.postData()).toBe(JSON.stringify({ query: " WEST " }));
  expect(read.headers()["authorization"]).toBeUndefined();
  expect(page.url()).not.toContain("WEST");
  await expect(lookup.locator("mark").first()).toHaveText("west");
  await lookup
    .getByRole("link", { name: "Open observed version" })
    .first()
    .click();
  await expect(
    inspector(page).getByRole("heading", { name: "Observed version" }),
  ).toBeVisible();

  await page.getByRole("link", { name: "Setup" }).click();
  await expect(page.getByRole("heading", { name: "Connection" })).toBeVisible();
  await expect(page.getByText("Journal connection verified")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Backend capture" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Execution capture" }),
  ).toBeVisible();
  await expect(
    page.getByText("Capture completeness unverified", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("Known capture gaps", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("Capture queue was full")).toBeVisible();
  await expect(page.getByText("Delivery could not be confirmed")).toHaveCount(
    2,
  );
  await expect(
    page.getByText("MemSpec rules are unavailable in this deployment."),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Runtime & Limits" }),
  ).toBeVisible();
});

test("fails closed for a foreign reference and locks on revoked access", async ({
  page,
}) => {
  const first = eventFixture.parse(observations.events[0]);
  await page.goto(url("event", first.event_id, execution));
  await signIn(page);
  await expect(inspector(page).getByRole("alert")).toHaveText(
    "The requested evidence is unavailable.",
  );
  await expect(
    inspector(page).getByText("The deployment uses the west region."),
  ).toHaveCount(0);
  await page.goto(url("event", first.event_id, source));
  await expect(
    inspector(page).getByRole("heading", { name: "Memory write" }),
  ).toBeVisible();
  await page.context().clearCookies();
  await page.getByRole("button", { name: "Refresh" }).click();
  await expect(page.getByLabel("Journal read token")).toBeVisible();
  await expect(inspector(page)).toHaveCount(0);
  expect(new URL(page.url()).searchParams.has("id")).toBe(false);
});

test("shows one Inspector at desktop and narrow widths and supports keyboard tabs", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const first = eventFixture.parse(observations.events[0]);
  await page.goto(url("event", first.event_id, source));
  await signIn(page);
  const detail = inspector(page);
  await expect(detail).toHaveCount(1);
  const evidenceTab = page.getByRole("tab", { name: "Evidence" });
  await evidenceTab.focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Verification" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(detail).toHaveCount(1);
  await page.setViewportSize({ width: 390, height: 760 });
  await expect(
    detail.getByRole("heading", { name: "Memory write" }),
  ).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(391);
});

test("opens a verified previous version from the updated record", async ({
  page,
}) => {
  test.skip(!process.env["MEMSCOPE_TEST_TRANSITION"]);
  await page.goto(url("event", "3370e812-8c5f-4f60-a6ce-ebc0441274d8", source));
  await signIn(page);
  const detail = inspector(page);
  await detail.getByRole("link", { name: "Open observed version" }).click();
  await expect(
    detail.getByText("Updated observed text.", { exact: true }),
  ).toBeVisible();
  await detail.getByRole("link", { name: "Previous version" }).click();
  await expect(
    detail.getByText("Original observed text.", { exact: true }),
  ).toBeVisible();
  await expect(
    detail.getByRole("link", { name: "Previous version" }),
  ).toHaveCount(0);
});

test("traces an authenticated caller to the original task start", async ({
  page,
}) => {
  test.skip(!process.env["MEMSCOPE_TEST_AUTHENTICATION"]);
  const fixture = runFixture.parse(authenticatedObservations.events[0]);
  await page.goto(url("run", fixture.run_id, execution));
  await signIn(page);
  const detail = inspector(page);
  await detail.getByRole("link", { name: "Open task start event" }).click();
  await expect(
    detail.getByRole("heading", { name: "Task started" }),
  ).toBeVisible();
  await expect(detail.getByText("fixture-user", { exact: true })).toBeVisible();
  await expect(detail.getByText("local-entry", { exact: true })).toBeVisible();
  await expect(
    detail.getByText("unix_peer_credentials", { exact: true }),
  ).toBeVisible();
});

test("opens an observed snapshot and preserves uncertainty after later evidence", async ({
  page,
}) => {
  await page.goto(url("event", "248f4c1c-6d3f-4e17-a7f0-7469d365f546", source));
  await signIn(page);
  const detail = inspector(page);
  await expect(
    detail.getByRole("heading", { name: "Verified snapshot" }),
  ).toBeVisible();
  await detail.getByRole("link", { name: "Open observed version" }).click();
  const state = detail.getByRole("region", { name: "Current state" });
  await expect(state.getByText("Known at snapshot")).toBeVisible();
  await state.getByRole("link", { name: "Open verified snapshot" }).click();
  await expect(
    detail.getByRole("heading", { name: "Verified snapshot" }),
  ).toBeVisible();
  await page.goto(url("event", "446aed3d-606d-4e8b-a0df-c1e45765f901", source));
  await detail.getByRole("link", { name: "Open observed version" }).click();
  await expect(state.getByText("Unknown.", { exact: true })).toBeVisible();
  await expect(
    state.getByRole("link", { name: "Open verified snapshot" }),
  ).toBeVisible();
});

test("loads a captured attachment only on demand and never treats the text as markup", async ({
  page,
}) => {
  const event = eventFixture.parse(runObservations.events[0]);
  const eventPath = `**/v1/events/${execution}/${event.event_id}`;
  const seen: number[] = [];
  await page.route(eventPath, async (route) => {
    const response = await route.fetch();
    const event = z
      .object({})
      .loose()
      .parse(await response.json());
    await route.fulfill({
      response,
      json: {
        ...event,
        contents: [
          {
            field: "model_context",
            status: "partial",
            chunks: 3,
            received: 2,
            byte_length: "62",
          },
        ],
      },
    });
  });
  await page.route(`${eventPath}/content/model_context/*`, (route) => {
    const path = new URL(route.request().url()).pathname;
    const index = Number(path.split("/").at(-1));
    seen.push(index);
    return index === 1
      ? route.fulfill({ status: 404, json: { error: "not_found" } })
      : route.fulfill({
          json: {
            index,
            text: index === 0 ? "<em>Observed 🌱</em>" : "Closing fragment",
          },
        });
  });

  await page.goto(url("event", event.event_id, execution));
  await signIn(page);
  const detail = inspector(page);
  await expect(
    detail.getByRole("heading", { name: "Model context recorded" }),
  ).toBeVisible();
  expect(seen).toEqual([]);
  await detail
    .getByText("Full recorded model context", { exact: true })
    .click();
  await expect(
    detail.getByText("<em>Observed 🌱</em>", { exact: true }),
  ).toBeVisible();
  await expect(detail.locator("em")).toHaveCount(0);
  await expect(
    detail.getByText("Capture incomplete. Received 2 of 3 parts.", {
      exact: true,
    }),
  ).toBeVisible();
  await detail.getByRole("button", { name: "Next part" }).click();
  await expect(detail.getByRole("alert")).toHaveText(
    "The requested evidence is unavailable.",
  );
  await detail.getByRole("button", { name: "Next part" }).click();
  await expect(
    detail.getByText("Closing fragment", { exact: true }),
  ).toBeVisible();
  expect(seen).toEqual([0, 1, 2]);
  await detail.getByRole("button", { name: "Close Inspector" }).click();
  await expect(page.getByText("Closing fragment", { exact: true })).toHaveCount(
    0,
  );
});
