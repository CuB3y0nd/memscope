import { expect, test, type Page } from "@playwright/test";
import { z } from "zod";
import deletionObservations from "../../../tests/contracts/deletion-observations.json" with { type: "json" };
import observations from "../../../tests/contracts/observations.json" with { type: "json" };
import extractionObservations from "../../../tests/contracts/extraction-observations.json" with { type: "json" };
import runObservations from "../../../tests/contracts/run-observations.json" with { type: "json" };
import authenticatedObservations from "../../../tests/contracts/task-authentication-observations.json" with { type: "json" };
import taskStartObservations from "../../../tests/contracts/task-start-observations.json" with { type: "json" };

const fixture = z.object({
  event_id: z.string(),
  payload: z.object({
    text: z.string(),
    native_times: z.object({ created_at: z.string() }),
  }),
});
const task = z.object({ payload: z.object({ run_id: z.string() }) });

test("follows extraction inputs through a confirmed write and back", async ({
  page,
}) => {
  const { baseUrl, token } = journalCredentials();
  const operation = z
    .object({ event_id: z.string() })
    .parse(extractionObservations.events[0]);
  await page.goto(
    `${baseUrl}/#/timeline/contract-source/${operation.event_id}`,
  );
  await enterToken(page, token);
  await expect(
    page.getByText("Memory extraction", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Extraction inputs" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Extraction response" }),
  ).toBeVisible();
  await expect(
    page.locator("pre > code").filter({
      hasText: "User kept a notebook in the west locker.",
    }),
  ).toBeVisible();
  await expect(
    page.locator("pre > code").filter({ hasText: "Notebook moved east." }),
  ).toBeVisible();
  await expect(page.getByText("Empty", { exact: true })).toBeVisible();
  const writes = page.getByRole("region", { name: "Confirmed writes" });
  await expect(
    writes.getByText("The notebook is in the east locker."),
  ).toBeVisible();
  await writes.getByRole("link", { name: "View memory" }).click();
  await page.getByRole("link", { name: "View capture event" }).click();
  const memoryLink = page.getByRole("link", { name: "View memory" });
  const extractionLink = page.getByRole("link", { name: "View extraction" });
  await expect(memoryLink).toBeVisible();
  await expect(extractionLink).toBeVisible();
  const [memory, extraction] = await Promise.all([
    memoryLink.boundingBox(),
    extractionLink.boundingBox(),
  ]);
  if (!memory || !extraction) throw new Error("Missing write actions");
  expect(extraction.x).toBeGreaterThan(memory.x + memory.width);
  await extractionLink.click();
  await expect(writes).toBeVisible();
});

test("follows a recorded deletion without losing the earlier memory", async ({
  page,
}) => {
  const { baseUrl, token } = journalCredentials();
  const write = z
    .object({
      event_id: z.string(),
      payload: z.object({ text: z.string() }),
    })
    .parse(deletionObservations.events[0]);
  await page.goto(`${baseUrl}/#/timeline/contract-source/${write.event_id}`);
  await enterToken(page, token);
  await page.getByRole("link", { name: "View memory" }).click();
  await expect(page.getByText(write.payload.text)).toBeVisible();
  const head = page.getByRole("region", { name: "Current state" });
  await expect(head.getByText("Unknown", { exact: true })).toBeVisible();
  await head.getByRole("link", { name: "View recorded deletion" }).click();
  await expect(
    page.getByRole("heading", { name: "Deletion recorded" }),
  ).toBeVisible();
  const history = page.getByRole("region", { name: "Recorded history" });
  await expect(history.getByText(write.payload.text)).toBeVisible();
  await history.getByRole("link", { name: "View version" }).click();
  await expect(page.getByText(write.payload.text)).toBeVisible();
  await expect(head.getByText("Unknown", { exact: true })).toBeVisible();

  await page.getByRole("link", { name: "Timeline", exact: true }).click();
  const deletion = page
    .getByRole("article")
    .filter({
      has: page.getByText("Observed text 21", { exact: true }),
    })
    .filter({
      has: page.getByRole("heading", { name: "Deletion recorded" }),
    });
  await expect(deletion.getByRole("link")).toHaveCount(1);
  await deletion.getByRole("link", { name: "Deletion recorded" }).click();
  await expect(history.getByRole("link", { name: "View version" })).toHaveCount(
    20,
  );
  await expect(
    history.getByText("Ordered by when the Journal received each version."),
  ).toBeVisible();
});

function journalCredentials() {
  const baseUrl = process.env["MEMSCOPE_URL"];
  const token = process.env["MEMSCOPE_READ_TOKEN"];
  if (!baseUrl || !token)
    throw new Error("Run the browser suite with ./scripts/check browser");
  return { baseUrl, token };
}

test("opens a verified snapshot and preserves it after later evidence", async ({
  page,
}) => {
  const { baseUrl, token } = journalCredentials();
  await page.goto(
    `${baseUrl}/#/timeline/contract-source/248f4c1c-6d3f-4e17-a7f0-7469d365f546`,
  );
  await enterToken(page, token);
  await expect(
    page.getByRole("heading", { name: "Verified snapshot" }),
  ).toBeVisible();
  await page.getByRole("link", { name: "View memory" }).click();
  const state = page.getByRole("region", { name: "Current state" });
  await expect(state.getByText("Known at snapshot")).toBeVisible();
  await state.getByRole("link", { name: "View verified snapshot" }).click();
  await expect(
    page.getByRole("heading", { name: "Verified snapshot" }),
  ).toBeVisible();

  await page.goto(
    `${baseUrl}/#/timeline/contract-source/446aed3d-606d-4e8b-a0df-c1e45765f901`,
  );
  await page.getByRole("link", { name: "View memory" }).click();
  await expect(state.getByText("Unknown", { exact: true })).toBeVisible();
  await expect(
    state.getByRole("link", { name: "View verified snapshot" }),
  ).toBeVisible();
});

async function enterToken(page: Page, token: string) {
  await page.getByLabel("Workbench read token").fill(token);
  await page.getByRole("button", { name: "Open Journal" }).click();
}

test("opens a verified previous version from the updated record", async ({
  page,
}) => {
  test.skip(!process.env["MEMSCOPE_TEST_TRANSITION"]);
  const { baseUrl, token } = journalCredentials();
  await page.goto(
    `${baseUrl}/#/timeline/contract-source/3370e812-8c5f-4f60-a6ce-ebc0441274d8`,
  );
  await enterToken(page, token);
  await page.getByRole("link", { name: "View memory" }).click();
  await expect(page.getByText("Updated observed text.")).toBeVisible();
  await page.getByRole("link", { name: "View previous version" }).click();
  await expect(page.getByText("Original observed text.")).toBeVisible();
  await expect(
    page.getByRole("link", { name: "View previous version" }),
  ).toHaveCount(0);
});

async function openFixtureVersion(page: Page) {
  const { baseUrl, token } = journalCredentials();
  const write = fixture.parse(observations.events[0]);
  const event = await page.request.get(
    `${baseUrl}/v1/events/contract-source/${write.event_id}`,
    { headers: { Authorization: `Bearer ${token}` } },
  );
  await expect(event).toBeOK();
  const version = z
    .object({ observed_version_id: z.uuid() })
    .parse(await event.json());
  return page
    .getByRole("link", { name: "View memory" })
    .and(page.locator(`a[href="#/memories/${version.observed_version_id}"]`))
    .click();
}

test("recovers from a denied token and follows a recorded use to the original context", async ({
  page,
}) => {
  const { baseUrl, token } = journalCredentials();
  const write = fixture.parse(observations.events[0]);
  const run = task.parse(runObservations.events[0]);
  await page.goto(baseUrl);
  await enterToken(page, "invalid");
  await expect(page.getByRole("alert")).toHaveText(
    "This read token was rejected.",
  );
  await expect.poll(() => page.evaluate(() => sessionStorage.length)).toBe(0);
  await enterToken(page, token);
  await openFixtureVersion(page);
  const head = page.getByRole("region", { name: "Current state" });
  await expect(head.getByText("Unknown", { exact: true })).toBeVisible();
  await expect(
    head.getByText(
      "The Journal recorded multiple versions. Their native write order is unknown.",
    ),
  ).toBeVisible();
  await expect(page.getByText(write.payload.text)).toBeVisible();
  await expect(
    page.getByText(write.payload.native_times.created_at, { exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "View capture event" }).click();
  await page.getByRole("link", { name: "View memory" }).click();
  await expect(head.getByText("Unknown", { exact: true })).toBeVisible();
  const uses = page.getByRole("region", { name: "Recorded uses" });
  const items = uses.getByRole("listitem");
  await expect(items.first()).toBeVisible();
  const runLink = uses.locator(`a[href$="/${run.payload.run_id}"]`);
  await expect(runLink).toHaveCount(0);
  await uses.getByRole("button", { name: "Load older uses" }).click();
  await runLink.click();
  await expect(
    page.getByRole("heading", { name: "Recorded task input" }),
  ).toBeVisible();
  await expect(
    page
      .getByRole("region", { name: "Recorded task input" })
      .getByText("Which region does the deployment use?", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Recorded model context" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Recorded task result" }),
  ).toBeVisible();
  const recall = page.getByRole("region", { name: "Recorded recall" });
  const searches = recall.getByRole("article");
  await expect(searches).toHaveCount(2);
  const sentSearch = searches.first();
  await expect(
    sentSearch.getByText("Which region does the deployment use?", {
      exact: true,
    }),
  ).toBeVisible();
  const slots = sentSearch.getByRole("listitem");
  await expect(slots).toHaveCount(2);
  for (const slot of await slots.all()) {
    await expect(slot.getByText(write.payload.text)).toBeVisible();
  }
  await expect(slots.nth(0).getByText("Sent to the model")).toBeVisible();
  await expect(slots.nth(1).getByText("Sent to the model")).toHaveCount(0);
  await expect(
    slots.nth(1).getByText("Original version unverified"),
  ).toBeVisible();
  await expect(recall.getByText("Sent to the model")).toHaveCount(1);
  const traceSummary = page.getByText("Trace submitted memory", {
    exact: true,
  });
  await traceSummary.click();
  const trace = traceSummary.locator("..");
  await expect(
    trace.getByRole("link", { name: "Recall · result 1" }),
  ).toBeVisible();
  await expect(
    trace.getByRole("link", { name: "Original memory version" }),
  ).toBeVisible();
  await expect(
    trace.getByText(write.payload.text, { exact: true }),
  ).toBeVisible();
  await expect(trace.getByText(/^Journal received/).first()).toBeVisible();
  await expect(
    trace.getByRole("link", { name: "Original write" }),
  ).toBeVisible();
  await traceSummary.click();
  await slots.nth(0).getByRole("link", { name: "Sent to the model" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Model context recorded",
  );
  await traceSummary.focus();
  await page.keyboard.press("Enter");
  await expect(
    trace.getByRole("link", { name: "Original write" }),
  ).toBeVisible();
  await expect(trace.getByRole("link", { name: "Model request" })).toHaveCount(
    0,
  );
  await expect(
    trace.getByText(write.payload.text, { exact: true }),
  ).toHaveCount(0);
  await expect(page.getByText("Recorded task result")).toHaveCount(0);
  await page.getByRole("link", { name: "View run" }).click();
  await sentSearch.getByRole("link", { name: "Open original recall" }).click();
  await expect(
    page.getByRole("heading", { name: "Memory recalled" }),
  ).toBeVisible();
  await page.goBack();
  await expect(recall).toBeVisible();
  await expect(page.getByText("completed", { exact: true })).toBeVisible();
  await expect(
    page.getByText('"region": "west"', { exact: false }),
  ).toBeVisible();
  for (const [link, event] of [
    ["Open task start event", "Task started"],
    ["Open context event", "Model context recorded"],
    ["Open task result event", "Task result recorded"],
  ] as const) {
    await page.getByRole("link", { name: link }).click();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(event);
    await expect(page.getByRole("link", { name: "View run" })).toBeVisible();
    await expect(page.getByRole("alert")).toHaveCount(0);
    await page.goBack();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(
      "Run Inspector",
    );
  }
  await sentSearch.getByRole("link", { name: "Open original recall" }).click();
  await expect(
    page.getByText("Memory recalled", { exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "View memory" }).first().click();
  await expect(head).toBeVisible();
  await expect(page.getByText(write.payload.text)).toBeVisible();
  await page.getByRole("link", { name: "Timeline", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Timeline" })).toBeVisible();
  await page.getByRole("button", { name: "Load older events" }).click();
  await expect(
    page.getByRole("link", { name: "Model context recorded" }).first(),
  ).toBeVisible();
  const preview = page.getByRole("article").filter({
    has: page.getByRole("heading", { name: "Model context recorded" }),
  });
  await expect(
    preview
      .getByText("The deployment uses the west region.", { exact: true })
      .first(),
  ).toBeVisible();
  await preview
    .getByRole("link", { name: "Model context recorded" })
    .first()
    .click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Model context recorded",
  );
  await expect(traceSummary).toBeVisible();
});

test("shows explicit failure and cancellation without a model or answer", async ({
  page,
}) => {
  const { baseUrl, token } = journalCredentials();
  for (const outcome of ["failed", "cancelled"] as const) {
    const event = runObservations.events.find(
      (item) => item.payload.outcome === outcome,
    );
    if (!event) throw new Error(`Missing ${outcome} task fixture`);
    await page.goto(`${baseUrl}/#/runs/task-source/${event.payload.run_id}`);
    const access = page.getByLabel("Workbench read token");
    if (outcome === "failed") await enterToken(page, token);
    await expect(access).toHaveCount(0);
    await expect(page.getByText(outcome, { exact: true })).toBeVisible();
    await expect(page.getByText("No task start was recorded.")).toBeVisible();
    await expect(page.getByText("No task output was captured.")).toBeVisible();
    const recall = page.getByRole("region", { name: "Recorded recall" });
    await expect(
      recall.getByText(
        outcome === "failed"
          ? "No recall was recorded for this run."
          : "No memories returned.",
        { exact: true },
      ),
    ).toBeVisible();
    await expect(recall.getByText("Sent to the model")).toHaveCount(0);
    await expect(page.getByText("Recorded model", { exact: true })).toHaveCount(
      0,
    );
    await page.getByRole("link", { name: "Open task result event" }).click();
    await expect(page.getByText(outcome, { exact: true })).toBeVisible();
  }
});

test("shows an omitted input on a run with only a task start", async ({
  page,
}) => {
  const { baseUrl, token } = journalCredentials();
  const start = task.parse(taskStartObservations.events[1]);
  await page.goto(`${baseUrl}/#/runs/task-source/${start.payload.run_id}`);
  await enterToken(page, token);
  await expect(page.getByText("Task input was omitted.")).toBeVisible();
  await expect(page.getByText("Unknown", { exact: true })).toBeVisible();
  await expect(
    page.getByText("Task outcome unknown.", { exact: false }),
  ).toBeVisible();
  const note = page.getByRole("complementary", {
    name: "What to inspect first",
  });
  await expect(
    note.getByText("The recorded task input is incomplete or unavailable."),
  ).toBeVisible();
  await note.getByRole("link", { name: "Inspect task entry" }).click();
  await expect(
    page.getByRole("heading", { name: "Task started" }),
  ).toBeVisible();
  await expect(page.getByText("Task input was omitted.")).toBeVisible();
  await expect(page.getByRole("link", { name: "View run" })).toBeVisible();
  await expect(
    page.getByText("Task outcome unknown.", { exact: false }),
  ).toHaveCount(0);
  await expect(page.getByText("Trace submitted memory")).toHaveCount(0);
});

test("traces an authenticated caller to the original task start", async ({
  page,
}) => {
  test.skip(!process.env["MEMSCOPE_TEST_AUTHENTICATION"]);
  const { baseUrl, token } = journalCredentials();
  const start = task.parse(authenticatedObservations.events[0]);
  await page.goto(`${baseUrl}/#/runs/task-source/${start.payload.run_id}`);
  await enterToken(page, token);
  const subject = page.getByText("fixture-user · local-entry");
  await expect(subject).toBeVisible();
  await expect(page.getByText("unix peer credentials")).toBeVisible();
  await page.getByRole("link", { name: "Open task start event" }).click();
  await expect(
    page.getByRole("heading", { name: "Task started" }),
  ).toBeVisible();
  await expect(subject).toBeVisible();
});

test("searches observed memory text and restores recent versions", async ({
  page,
}) => {
  const { baseUrl, token } = journalCredentials();
  await page.goto(`${baseUrl}/#/memories`);
  await enterToken(page, token);
  const input = page.getByLabel("Search recorded memory text");
  const searchPaths: string[] = [];
  page.on("request", (request) => {
    const { pathname } = new URL(request.url());
    if (pathname.startsWith("/v1/memories/search")) searchPaths.push(pathname);
  });
  await input.fill(" WEST ");
  const [searchRequest] = await Promise.all([
    page.waitForRequest((request) =>
      request.url().includes("/v1/memories/search"),
    ),
    page.getByRole("button", { name: "Search", exact: true }).click(),
  ]);
  expect(new URL(searchRequest.url()).search).toBe("");
  expect(searchRequest.method()).toBe("POST");
  expect(searchRequest.postDataJSON()).toEqual({ query: " WEST " });
  await expect(
    page
      .getByText("The deployment uses the west region.", { exact: true })
      .first(),
  ).toBeVisible();
  await expect(
    page.getByText("The deployment uses the east region.", { exact: true }),
  ).toHaveCount(0);
  for (const article of await page.getByRole("article").all()) {
    await expect(article).toContainText(/west/i);
  }
  const marks = page.getByRole("article").locator("mark");
  await expect(marks.first()).toHaveText("west");
  expect(searchPaths).toEqual(["/v1/memories/search"]);
  await input.fill("draft query");
  await expect(marks.first()).toHaveText("west");

  await page.getByRole("link", { name: "View memory" }).first().click();
  await expect(
    page.getByRole("link", { name: "View capture event" }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Back to memories" }).click();

  const unicodeQuery = "🚀".repeat(65);
  await input.fill(unicodeQuery);
  const [unicodeRequest] = await Promise.all([
    page.waitForRequest((request) =>
      request.url().includes("/v1/memories/search"),
    ),
    page.getByRole("button", { name: "Search", exact: true }).click(),
  ]);
  expect(unicodeRequest.postDataJSON()).toEqual({ query: unicodeQuery });
  await expect(
    page.getByText("No recorded memories match this search."),
  ).toBeVisible();

  await page.route("**/v1/memories/search", (route) =>
    route.fulfill({ status: 503, json: { error: "search_timeout" } }),
  );
  await input.fill("New search");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  expect(searchPaths.every((path) => path === "/v1/memories/search")).toBe(
    true,
  );
  await expect(
    page.getByText("No recorded memories match this search."),
  ).toHaveCount(0);
  await page.unroute("**/v1/memories/search");

  await input.fill("%");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(
    page.getByText("No recorded memories match this search.", { exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: "View memory" })).toHaveCount(0);

  await input.fill("west regiion");
  await input.press("Enter");
  await expect(
    page.getByText("No exact matches. Showing similar text."),
  ).toBeVisible();
  expect(searchPaths.slice(-2)).toEqual([
    "/v1/memories/search",
    "/v1/memories/search/similar",
  ]);
  const similar = page
    .getByRole("article")
    .filter({ hasText: "The deployment uses the west region." });
  await expect(similar.first()).toBeVisible();
  await expect(similar.first().locator("mark")).toHaveText("west region");
  await similar.first().getByRole("link", { name: "View memory" }).click();
  await expect(
    page.getByRole("link", { name: "View capture event" }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Back to memories" }).click();

  await page.route("**/v1/memories/search/similar", (route) =>
    route.fulfill({ status: 503, json: { error: "search_timeout" } }),
  );
  await input.fill("unmatched phrase");
  await input.press("Enter");
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(
    page.getByText("No recorded memories match this search."),
  ).toHaveCount(0);
  await page.unroute("**/v1/memories/search/similar");

  await input.press("Enter");
  await expect(
    page.getByText("No recorded memories match this search."),
  ).toBeVisible();
  expect(searchPaths.at(-1)).toBe("/v1/memories/search/similar");

  await input.fill("2099");
  await input.press("Enter");
  await expect(
    page.getByText("No recorded memories match this search."),
  ).toBeVisible();
  expect(searchPaths.at(-1)).toBe("/v1/memories/search");
  await page.getByRole("button", { name: "Clear search" }).click();
  await expect(input).toHaveValue("");
  await expect(marks).toHaveCount(0);
  await expect(
    page
      .getByText("The deployment uses the west region.", { exact: true })
      .first(),
  ).toBeVisible();
});

test("mounts one current-state panel only on the version detail after navigation", async ({
  page,
}) => {
  const { baseUrl, token } = journalCredentials();
  await page.goto(baseUrl);
  await enterToken(page, token);
  await openFixtureVersion(page);

  const head = page.getByRole("region", { name: "Current state" });
  await expect(head).toHaveCount(1);
  for (const destination of ["Timeline", "Memories", "Timeline"]) {
    await page.getByRole("link", { name: destination, exact: true }).click();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(
      destination,
    );
    await expect(head).toHaveCount(0);
    await page.goBack();
    await expect(head).toHaveCount(1);
  }
});

test("remembers accepted access across reloads in the same tab", async ({
  page,
  context,
}) => {
  const { baseUrl, token } = journalCredentials();
  await page.goto(baseUrl);
  await enterToken(page, token);
  await openFixtureVersion(page);

  const head = page.getByRole("region", { name: "Current state" });
  const versionUrl = page.url();
  await expect(head.getByText("Unknown", { exact: true })).toBeVisible();
  await page.reload();
  await expect(head.getByText("Unknown", { exact: true })).toBeVisible();
  await expect(page.getByLabel("Workbench read token")).toBeHidden();

  await page.goto(`${baseUrl}/#/memories/00000000-0000-0000-0000-000000000000`);
  await expect(page.getByRole("alert")).toHaveText(
    "The requested record was not found.",
  );
  await page.reload();
  await expect(page.getByRole("alert")).toHaveText(
    "The requested record was not found.",
  );
  await page.goto(versionUrl);
  await expect(head.getByText("Unknown", { exact: true })).toBeVisible();

  const otherTab = await context.newPage();
  try {
    await otherTab.goto(versionUrl);
    await expect(otherTab.getByLabel("Workbench read token")).toBeVisible();
    await expect(
      otherTab.getByRole("region", { name: "Current state" }),
    ).toHaveCount(0);
  } finally {
    await otherTab.close();
  }
});

test("forgets access when the Journal rejects a detail request", async ({
  page,
}) => {
  const { baseUrl, token } = journalCredentials();
  await page.goto(baseUrl);
  await enterToken(page, token);

  const headPath = "**/v1/memory-versions/*/head";
  await page.route(headPath, (route) =>
    route.continue({
      headers: {
        ...route.request().headers(),
        authorization: "Bearer expired",
      },
    }),
  );
  const rejection = page.waitForResponse(
    (response) => response.url().endsWith("/head") && response.status() === 401,
  );
  await openFixtureVersion(page);
  await rejection;
  const head = page.getByRole("region", { name: "Current state" });
  await expect(page.getByLabel("Workbench read token")).toBeVisible();
  await expect(page.getByRole("alert")).toHaveText(
    "This read token was rejected.",
  );
  await expect(head).toHaveCount(0);
  await expect.poll(() => page.evaluate(() => sessionStorage.length)).toBe(0);

  await page.unroute(headPath);
  await page.reload();
  await expect(page.getByLabel("Workbench read token")).toBeVisible();
  await expect(head).toHaveCount(0);
  await enterToken(page, token);
  await expect(head.getByText("Unknown", { exact: true })).toBeVisible();
});
