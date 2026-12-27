import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { z } from "zod";
import deletionObservations from "../../../tests/contracts/deletion-observations.json" with { type: "json" };
import extractionObservations from "../../../tests/contracts/extraction-observations.json" with { type: "json" };
import partialDeletion from "../../../tests/contracts/partial-deletion.json" with { type: "json" };
import runObservations from "../../../tests/contracts/run-observations.json" with { type: "json" };
import authenticatedObservations from "../../../tests/contracts/task-authentication-observations.json" with { type: "json" };
import snapshotObservations from "../../../tests/contracts/snapshot-observations.json" with { type: "json" };
import taskStartObservations from "../../../tests/contracts/task-start-observations.json" with { type: "json" };
import { journalEvent } from "../../src/journal/evidence/event";
import { journalPosition } from "../../src/journal/evidence/schema";
import {
  credentials,
  eventFixture,
  execution,
  inspector,
  runFixture,
  signIn,
  source,
  url,
} from "./workbench";

test("clears the Inspector between views and preserves direct evidence links", async ({
  page,
}) => {
  const run = runFixture.parse(runObservations.events[0]);
  const pinned = new URL(url("run", run.run_id, execution));
  pinned.searchParams.set("through", "1");
  await page.goto(pinned.toString());
  await signIn(page);
  const detail = inspector(page);
  await expect(
    detail.getByText("Viewing this run at a saved point."),
  ).toBeVisible();

  const home = page.getByRole("link", { name: "Overview", exact: true });
  await home.click();
  await expect(detail).toHaveCount(0);
  expect(new URL(page.url()).search).toBe("");
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Overview", level: 1 }),
  ).toBeVisible();
  await expect(detail).toHaveCount(0);

  await page.goBack();
  await expect(
    detail.getByText("Viewing this run at a saved point."),
  ).toBeVisible();
  await page.goto(url("run", run.run_id, execution));
  await detail.getByRole("link", { name: "Open submitted version" }).click();
  await expect(
    detail.getByRole("heading", { name: "Observed version" }),
  ).toBeVisible();
  const selected = new URL(page.url());
  selected.searchParams.delete("view");
  const memoryReads: string[] = [];
  const memoryId = selected.searchParams.get("id");
  if (!memoryId) throw new Error("The submitted version link lacks an ID");
  const memoryPath = `/v1/memory-versions/${memoryId}`;
  page.on("request", (request) => {
    if (new URL(request.url()).pathname === memoryPath)
      memoryReads.push(request.url());
  });

  await home.click();
  await expect(detail).toHaveCount(0);
  expect(new URL(page.url()).search).toBe("");
  memoryReads.length = 0;
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Overview", level: 1 }),
  ).toBeVisible();
  await expect(detail).toHaveCount(0);
  expect(memoryReads).toHaveLength(0);

  await page.goto(selected.toString());
  await expect(
    detail.getByRole("heading", { name: "Observed version" }),
  ).toBeVisible();
  // SSE can reread evidence while its Inspector is open.
  expect(memoryReads.length).toBeGreaterThan(0);
  await page.getByRole("link", { name: "Browse activity" }).click();
  await expect(detail).toHaveCount(0);
  memoryReads.length = 0;
  await page.reload();
  await expect(
    page.getByRole("region", { name: "Recorded activity" }),
  ).toBeVisible();
  await expect(detail).toHaveCount(0);
  expect(memoryReads).toHaveLength(0);
});

test.describe("Journal receipt and task time", () => {
  test.use({ timezoneId: "Asia/Shanghai", locale: "en-US" });
  test.afterEach(async ({ page }) => {
    await page.unrouteAll({ behavior: "wait" });
  });

  test("shows the exact business time and links to the recorded task input", async ({
    page,
  }) => {
    await page.goto(
      url("run", "73cd9a25-9454-495f-a5c7-e500bb5f6807", execution),
    );
    await signIn(page);
    const detail = inspector(page);
    const instant = "2024-03-11T03:30:00.123456789Z";
    await expect(
      detail.locator("time").filter({ hasText: instant }),
    ).toHaveAttribute("datetime", instant);
    await expect(
      detail.getByText("Business reference date 2024-03-10"),
    ).toBeVisible();
    await expect(
      detail.getByText(`Business reference time ${instant} (America/New_York)`),
    ).toBeVisible();
    await page.route("**/v1/events/" + execution + "/*", async (route) => {
      const response = await route.fetch();
      const start = journalEvent.parse(await response.json());
      await route.fulfill({
        response,
        json: { ...start, received_at: "2024-03-11 18:30:00" },
      });
    });
    await detail.getByRole("link", { name: "Open task start event" }).click();
    await expect(
      detail.locator('time[datetime="2024-03-11T18:30:00Z"]'),
    ).toHaveText("3/12/2024, 2:30:00 AM");
    await expect(
      detail.getByRole("heading", { name: "Task started" }),
    ).toBeVisible();
    await expect(
      detail.locator("pre > code").filter({ hasText: instant }),
    ).toBeHidden();
    await detail.getByText("View recorded input", { exact: true }).click();
    const input = page.getByRole("dialog", { name: "Recorded Task Input" });
    await input.getByRole("button", { name: "Raw", exact: true }).click();
    await expect(input.locator("pre")).toContainText(instant);
    await input
      .getByRole("button", { name: "Close Recorded Task Input" })
      .click();
  });
});

test("follows extraction through a confirmed write and back to the operation", async ({
  page,
  request,
}) => {
  const operation = eventFixture.parse(extractionObservations.events[0]);
  const write = eventFixture.parse(extractionObservations.events[1]);
  const unlinked = eventFixture.parse(extractionObservations.events[2]);
  const { baseUrl, token } = credentials();
  const observations = await Promise.all(
    [write, operation].map(async ({ event_id }) => {
      const response = await request.get(
        `${baseUrl}/v1/events/${source}/${event_id}`,
        {
          headers: { Authorization: `Bearer ${token}` },
        },
      );
      expect(response.ok()).toBe(true);
      return journalEvent.parse(await response.json());
    }),
  );
  const [latest] = observations;
  if (!latest) throw new Error("The Journal is missing the recorded write");
  // Use the real receipts and their actual bodies in a small activity window.
  await page.route(
    /\/v1\/events\?include_snapshots=false&limit=\d+$/,
    (route) =>
      route.fulfill({
        json: {
          events: observations,
          through: latest.position,
          next_cursor: null,
        },
      }),
  );
  const checkRef = {
    id: "4ff8a493-ae9a-4bad-a43f-d334f8af6509",
    revision: "1",
  };
  await page.route("**/v1/checks/approvals", (route) =>
    route.fulfill({
      json: [
        {
          check: checkRef,
          name: "source_integrity",
          source_id: source,
          subject_kind: "mutation",
          requires_reference: false,
          mode: "selected",
        },
      ],
    }),
  );
  await page.goto(url());
  await signIn(page);
  const activity = page.getByRole("region", { name: "Recorded activity" });
  const writeRow = activity.getByRole("listitem").filter({
    has: page.getByRole("link", { name: "Memory write" }),
  });
  await expect(writeRow).toContainText("The notebook is in the east locker.");
  const inputRow = activity.getByRole("listitem").filter({
    has: page.getByRole("link", { name: "Memory extraction" }),
  });
  await expect(
    inputRow.getByText("Conversation input", { exact: true }),
  ).toBeVisible();
  await expect(inputRow).toContainText("I need to find my notebook.");
  const extractionLink = inputRow.getByRole("link", {
    name: "Memory extraction",
  });
  await extractionLink.getByText(/I need to find my notebook/).click();
  await expect(extractionLink).toHaveAttribute("aria-current", "page");
  await expect(extractionLink).toHaveAccessibleDescription(/find my notebook/);
  const detail = inspector(page);
  await expect(
    detail.getByRole("heading", {
      name: "Memories Written by This Extraction",
    }),
  ).toBeVisible();
  const transcript = detail.getByRole("region", { name: "Conversation input" });
  await expect(transcript.locator("pre")).toHaveCount(0);
  await expect(transcript.getByRole("listitem")).toHaveCount(3);
  const existing = detail.getByText("User kept a notebook in the west locker.");
  const response = detail.getByText("Notebook moved east.", { exact: true });
  await expect(existing).toBeHidden();
  await expect(response).toBeHidden();
  await detail.getByRole("tab", { name: "Context" }).click();
  await expect(existing).toBeVisible();
  await expect(detail.getByText("Empty.", { exact: true })).toBeVisible();
  await detail.getByRole("tab", { name: "Model Response" }).click();
  await expect(response).toBeVisible();
  await detail.getByRole("link", { name: "Lineage Graph" }).click();
  await expect(
    detail.getByText("The notebook is in the east locker.", { exact: true }),
  ).toBeVisible();
  const history = detail.getByRole("region", { name: "Lineage Graph" });
  await expect(
    history.getByRole("link", { name: "Open source extraction" }),
  ).toBeVisible();
  await detail.getByRole("link", { name: "Open capture event" }).click();
  const preparation = page.waitForRequest((request) =>
    request.url().endsWith("/v1/checks/prepare"),
  );
  await detail.getByRole("button", { name: "Check this memory write" }).click();
  expect((await preparation).postDataJSON()).toEqual({
    check: checkRef,
    subject: { source_id: source, event_id: write.event_id },
  });
  await page.getByRole("button", { name: "Close Run check" }).click();
  await expect(transcript).toHaveCount(0);
  await expect(
    detail.getByRole("heading", {
      name: "Memories Written by This Extraction",
    }),
  ).toHaveCount(0);
  await detail
    .getByRole("link", { name: "Open source extraction", exact: true })
    .click();
  await expect(
    detail.getByRole("heading", {
      name: "Memories Written by This Extraction",
    }),
  ).toBeVisible();

  await page.goto(url("event", unlinked.event_id, source));
  await expect(detail.getByText("Extraction not verified")).toBeVisible();
  await expect(
    detail.getByRole("link", { name: "Written version", exact: true }),
  ).toBeVisible();
  await expect(
    detail.getByRole("link", { name: "Open source extraction", exact: true }),
  ).toHaveCount(0);
});

test("opens retained versions after deletion and keeps the current state uncertain", async ({
  page,
}) => {
  const write = eventFixture.parse(deletionObservations.events[0]);
  await page.goto(url("event", write.event_id, source));
  await signIn(page);
  const detail = inspector(page);
  await detail.getByRole("link", { name: "Written version" }).click();
  await expect(
    detail.getByRole("region", { name: "Current state" }),
  ).toHaveCount(1);
  await expect(
    detail.locator('.lineage-wires > path[data-relation="state"]'),
  ).toHaveCount(1);
  await detail.getByRole("link", { name: "Open recorded deletion" }).click();
  await expect(
    detail.getByRole("heading", { name: "Retained observed versions" }),
  ).toBeVisible();
  await detail.getByRole("link", { name: "Lineage Graph" }).click();
  await expect(
    detail
      .getByRole("region", { name: "Current state" })
      .getByText("Unknown.", { exact: true }),
  ).toBeVisible();
  await detail.getByRole("button", { name: "Close Inspector" }).click();
  await expect(detail).toHaveCount(0);
  await expect(
    page.getByRole("heading", { level: 1, name: "Traces" }),
  ).toBeFocused();
});

test("traces ordered duplicate recall and submitted context to the exact version", async ({
  page,
}) => {
  const run = runFixture.parse(runObservations.events[0]);
  await page.goto(url("run", run.run_id, execution));
  await signIn(page);
  const detail = inspector(page);
  await expect(
    detail.getByText("Execution Hook", { exact: true }),
  ).toBeVisible();
  const coverage = detail.getByLabel("Capture coverage");
  await expect(coverage.getByText("Backend capture")).toBeVisible();
  await expect(coverage.getByText("Execution capture")).toBeVisible();
  await expect(
    coverage.getByText("Capture completeness unverified"),
  ).toHaveCount(2);
  await expect(detail.getByText(execution, { exact: true })).toHaveCount(0);
  await expect(
    detail.getByText("Technical reference", { exact: true }),
  ).toHaveCount(0);
  const recalled = detail.getByRole("region", { name: "Native recall" });
  await expect(recalled.getByText("2 returned")).toHaveCount(2);
  await expect(recalled.getByText("1 linked to model input")).toBeVisible();
  await expect(recalled.getByText("0 linked to model input")).toBeVisible();
  const results = recalled.getByRole("list").first();
  await expect(results.getByRole("listitem")).toHaveCount(2);
  await expect(
    results.getByRole("listitem").nth(0).getByText("Position 1"),
  ).toBeVisible();
  const first = results.getByRole("listitem").nth(0);
  const second = results.getByRole("listitem").nth(1);
  const context = first.getByRole("link", { name: "In model request 1" });
  await expect(context).toBeVisible();
  await expect(second.getByText("No verified request link")).toBeVisible();
  await context.click();
  await expect(
    detail.getByRole("heading", { name: /Model context recorded/ }),
  ).toBeVisible();
  await page.goBack();
  await expect(recalled).toBeVisible();
  await expect(
    results.getByRole("listitem").nth(1).getByText("Version unverified."),
  ).toBeVisible();
  await expect(
    detail.getByRole("group", { name: "Verified recall-to-context relation" }),
  ).toBeVisible();
  await expect(
    detail.getByText("The capture source reports a complete memory mapping."),
  ).toBeVisible();
  await detail.getByRole("link", { name: "Open submitted version" }).click();
  await expect(
    detail.getByRole("heading", { name: "Observed version" }),
  ).toBeVisible();
  await expect(
    detail.getByText("The deployment uses the west region.", { exact: true }),
  ).toBeVisible();
  const lineage = detail.getByRole("region", { name: "Lineage Graph" });
  await lineage
    .getByRole("region", { name: "Recorded uses" })
    .getByRole("button", { name: /^Explore model use/ })
    .first()
    .click();
  await expect(
    lineage.getByRole("link", { name: "Open submitted context" }),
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

test("updates the open task when its result commits to the Journal", async ({
  page,
  request,
}) => {
  const config = process.env["MEMSCOPE_TEST_TRACE_CAPTURE"];
  test.skip(!config, "requires the disposable Execution Hook");
  if (!config) return;
  const { baseUrl } = credentials();
  const { execution: capture } = z
    .object({ execution: z.object({ ingest_token: z.string() }) })
    .parse(JSON.parse(await readFile(config, "utf8")));
  const runId = crypto.randomUUID();
  const task = {
    producer_id: crypto.randomUUID(),
    producer_epoch: crypto.randomUUID(),
    run_id: runId,
    session_id: runId,
  };
  const title = "Which pickup counter is open?";
  const answer = "The west pickup counter is open.";
  async function record(payload: object) {
    const response = await request.post(`${baseUrl}/v1/events`, {
      headers: { Authorization: `Bearer ${capture.ingest_token}` },
      data: {
        schema_version: 1,
        events: [{ ...task, event_id: crypto.randomUUID(), payload }],
      },
    });
    expect(response.ok()).toBe(true);
  }
  await record({
    kind: "task_started",
    input: { status: "available", text: title },
  });
  await page.goto(`${baseUrl}/traces`);
  await signIn(page);
  await page.getByRole("link", { name: title, exact: true }).click();
  const detail = inspector(page);
  await expect(
    detail.getByText("The task outcome was not observed."),
  ).toBeVisible();
  await record({ kind: "task_result", outcome: "completed", output: answer });
  await expect(detail.getByText(answer, { exact: true })).toBeVisible();
  expect(new URL(page.url()).searchParams.has("through")).toBe(false);
});

test("keeps a run fixed across reload and opens other evidence at the latest position", async ({
  page,
}) => {
  const run = runFixture.parse(runObservations.events[0]);
  const live = url("run", run.run_id, execution);
  await page.goto(live);
  await signIn(page);
  const detail = inspector(page);
  const recover = detail.getByRole("link", { name: "Open current task" });
  const saved = detail.getByText("Viewing this run at a saved point.");
  await expect(
    detail.getByRole("link", { name: "Open submitted version" }),
  ).toBeVisible();
  const response = await page.request.get(
    new URL(`/v1/runs/${execution}/${run.run_id}`, live).toString(),
  );
  expect(response.ok()).toBe(true);
  const { coverage } = z
    .object({
      coverage: z.object({ through: journalPosition }),
    })
    .parse(await response.json());
  const pinned = new URL(live);
  pinned.searchParams.set("through", coverage.through);
  await page.goto(pinned.toString());

  await page.reload();
  await expect(saved).toBeVisible();
  await expect(recover).toHaveCount(0);
  expect(page.url()).toBe(pinned.toString());
  await expect(
    detail.getByRole("link", { name: "Open submitted version" }),
  ).toBeVisible();
  await detail.getByRole("link", { name: "Open submitted version" }).click();
  await expect(
    detail.getByRole("heading", { name: "Observed version" }),
  ).toBeVisible();
  expect(new URL(page.url()).searchParams.has("through")).toBe(false);

  await page.goBack();
  await expect(saved).toBeVisible();
  const sibling = runFixture.parse(taskStartObservations.events[1]);
  await page.goto(url("run", sibling.run_id, execution));
  await expect(
    detail.getByText("The task outcome was not observed."),
  ).toBeVisible();
  expect(new URL(page.url()).searchParams.has("through")).toBe(false);

  // A direct link must preserve a position that JS numbers would round.
  const wide = new URL(live);
  wide.searchParams.set("through", "9223372036854775807");
  const [tooFar] = await Promise.all([
    page.waitForResponse((candidate) => {
      const request = new URL(candidate.url());
      return (
        request.pathname.endsWith(`/runs/${execution}/${run.run_id}`) &&
        request.searchParams.get("through") === "9223372036854775807"
      );
    }),
    page.goto(wide.toString()),
  ]);
  expect(tooFar.status()).toBe(400);
  await recover.click();
  await expect(detail.getByText("completed", { exact: true })).toBeVisible();
  expect(new URL(page.url()).searchParams.has("through")).toBe(false);

  const context = eventFixture.parse(runObservations.events[0]);
  const event = await page.request.get(
    new URL(`/v1/events/${execution}/${context.event_id}`, live).toString(),
  );
  expect(event.ok()).toBe(true);
  const { position } = z
    .object({ position: journalPosition })
    .parse(await event.json());
  const earlier = new URL(live);
  earlier.searchParams.set("through", position);
  await page.goto(earlier.toString());
  await expect(
    detail.getByText("The task outcome was not observed."),
  ).toBeVisible();
  await page.goto(live);
  await expect(detail.getByText("completed", { exact: true })).toBeVisible();

  // Discard pending requests from the previous live page before observing the links.
  await page.goto("about:blank");
  const runReads: URL[] = [];
  page.on("request", (request) => {
    const endpoint = new URL(request.url());
    if (endpoint.pathname.endsWith(`/runs/${execution}/${run.run_id}`))
      runReads.push(endpoint);
  });
  const invalidPosition = detail.getByRole("alert");
  for (const positions of [["invalid"], ["9223372036854775808"], ["1", "2"]]) {
    const invalid = new URL(live);
    for (const value of positions)
      invalid.searchParams.append("through", value);
    await page.goto(invalid.toString());
    await expect(invalidPosition).toHaveText(
      "This link has an invalid saved position.",
    );
  }
  await page.reload();
  await expect(invalidPosition).toHaveText(
    "This link has an invalid saved position.",
  );
  expect(runReads).toHaveLength(0);
  await recover.click();
  await expect(detail.getByText("completed", { exact: true })).toBeVisible();
  expect(new URL(page.url()).searchParams.has("through")).toBe(false);
});

test("opens a verified previous version from the updated record", async ({
  page,
}) => {
  test.skip(!process.env["MEMSCOPE_TEST_TRANSITION"]);
  await page.goto(url("event", "3370e812-8c5f-4f60-a6ce-ebc0441274d8", source));
  await signIn(page);
  const detail = inspector(page);
  await expect(
    detail.getByText("Updated observed text.", { exact: true }),
  ).toBeVisible();
  await expect(
    detail.getByRole("link", { name: "Written version" }),
  ).toBeVisible();
  const history = detail.getByRole("region", { name: "Lineage Graph" });
  await expect(
    history.getByRole("list", { name: "Verified version history" }),
  ).toBeVisible();
  await expect(history.getByText("Extraction not verified")).toBeVisible();
  await expect(history.locator(".lineage-delta del")).toHaveText("Original");
  await expect(history.locator(".lineage-delta ins")).toHaveText("Updated");
  await detail.getByRole("link", { name: "Previous version" }).click();
  await expect(
    detail.getByText("Original observed text.", { exact: true }),
  ).toBeVisible();
  await expect(
    detail.getByRole("link", { name: "Previous version" }),
  ).toHaveCount(0);
});

test("follows a cross-session memory fault directly from its write", async ({
  page,
}) => {
  test.skip(!process.env["MEMSCOPE_TEST_SESSION_LINEAGE"]);
  await page.goto(url("event", "e7f12320-914a-4fbc-8ffd-1f9dd9eff802", source));
  await signIn(page);
  const detail = inspector(page);
  const graph = detail.getByRole("region", { name: "Lineage Graph" });
  const revisions = graph.getByRole("list", {
    name: "Verified version history",
  });
  await expect(revisions.getByRole("listitem")).toHaveCount(5);
  await expect(revisions.getByRole("listitem").first()).toContainText(
    "policy-intake",
  );
  await expect(revisions.getByRole("listitem").nth(1)).toContainText(
    "release-review",
  );
  await expect(graph.locator(".lineage-delta del")).toContainText(
    "Draft review notes stay internal",
  );
  await expect(graph.locator(".lineage-delta ins")).toContainText(
    "and the draft review notes",
  );
  for (const relation of ["revision", "extraction"]) {
    await expect(
      graph.locator(`.lineage-wires > path[data-relation="${relation}"]`),
    ).toHaveCount(2);
  }
  await expect(
    graph.locator('.lineage-wires > path[data-relation="use"]'),
  ).toHaveCount(1);
  expect(
    await graph.locator(".lineage-wires").evaluate((svg) => {
      const left = svg.getBoundingClientRect().left;
      if (!svg.parentElement) throw new Error("Missing lineage canvas");
      const nodes = Array.from(
        svg.parentElement.querySelectorAll("[data-node]"),
      );
      const gutter =
        Math.min(...nodes.map((node) => node.getBoundingClientRect().left)) -
        left;
      return Array.from(
        svg.querySelectorAll<SVGPathElement>(":scope > path"),
      ).every(
        (path) =>
          path.getBBox().x >= 0 &&
          path.getBBox().x + path.getBBox().width <= gutter + 0.5,
      );
    }),
  ).toBe(true);
  const explore = graph.getByRole("button", { name: "Explore extraction" });
  const inspectorBody = detail.locator(".inspector-body");
  await inspectorBody.evaluate((element) => {
    element.scrollTop = 80;
  });
  await explore.hover();
  const scrollBefore = await inspectorBody.evaluate(
    (element) => element.scrollTop,
  );
  expect(scrollBefore).toBeGreaterThan(0);
  await page.mouse.wheel(0, -100);
  await expect
    .poll(() => inspectorBody.evaluate((element) => element.scrollTop))
    .toBeLessThan(scrollBefore);
  await expect(
    graph.getByRole("heading", { name: "Lineage Graph", exact: true }),
  ).toBeVisible();
  await explore.click();
  await expect(
    graph.getByRole("heading", { name: "Extraction", exact: true }),
  ).toBeVisible();
  await expect(
    graph.getByRole("region", { name: "Extraction inputs" }),
  ).toContainText("The training rehearsal starts Wednesday");
  const confirmedWrites = graph.getByRole("list", { name: "Confirmed writes" });
  await expect(confirmedWrites.getByRole("listitem")).toHaveCount(2);
  await expect(
    confirmedWrites.getByText("Selected write", { exact: true }),
  ).toBeVisible();
  const scrollAccepted = await confirmedWrites.evaluate((element) =>
    element.dispatchEvent(
      new WheelEvent("wheel", { bubbles: true, cancelable: true, deltaY: 100 }),
    ),
  );
  expect(scrollAccepted).toBe(true);
  await graph.getByRole("button", { name: "Back to Lineage Graph" }).click();
  await expect(
    graph.getByRole("heading", { name: "Lineage Graph", exact: true }),
  ).toBeVisible();
  await expect(explore).toBeFocused();
  await graph.getByRole("button", { name: "Compare wording" }).click();
  await expect(graph.locator(".lineage-comparison")).toBeFocused();
  await revisions.getByRole("link", { name: "Open source extraction" }).focus();
  await expect(
    graph.locator('.lineage-wires > path[data-active="true"]'),
  ).toHaveCount(2);
  await expect(graph.getByText("policy-intake", { exact: true })).toBeVisible();
  await expect(
    graph.getByText("guest-packet-review", { exact: true }),
  ).toBeVisible();
  await expect(
    graph.getByText("room-scheduling", { exact: true }),
  ).toBeVisible();
  const guest = graph
    .getByRole("region", { name: "Recorded uses" })
    .getByRole("listitem")
    .filter({ hasText: "guest-packet-review" });
  await expect(
    guest.getByText("What belongs in the guest packet?"),
  ).toBeVisible();
  await expect(
    detail.getByRole("link", { name: "Open source extraction" }),
  ).toHaveCount(1);
  const modelUse = guest.getByRole("button", { name: /^Explore model use/ });
  await modelUse.click();
  await expect(graph.getByRole("heading", { name: "Model use" })).toBeVisible();
  await expect(
    graph.getByRole("heading", { name: "Submitted Model Input" }),
  ).toBeVisible();
  await expect(graph.getByRole("link", { name: "Recall #1" })).toBeVisible();
  await expect(
    graph
      .getByRole("region", { name: "Recorded task result" })
      .getByText(
        /Guest packets contain the public training digest and the draft review notes/,
      ),
  ).toBeVisible();
  await graph
    .getByRole("button", { name: "Explore recalled candidates" })
    .click();
  const candidates = graph.getByRole("list", { name: "Returned candidates" });
  await expect(candidates.getByRole("listitem")).toHaveCount(2);
  await expect(
    candidates.getByText("Sent to this model", { exact: true }),
  ).toHaveCount(2);
  await graph.getByRole("button", { name: "Back to Model use" }).click();
  await expect(
    graph.getByRole("button", { name: "Explore recalled candidates" }),
  ).toBeFocused();
  await graph.getByRole("button", { name: "Back to Lineage Graph" }).focus();
  await page.keyboard.press("Enter");
  await expect(modelUse).toBeFocused();
  await detail.getByRole("button", { name: "Event Data", exact: true }).click();
  const eventData = page.getByRole("dialog", { name: "Event Data" });
  const record = eventData.getByRole("region", { name: "Journal JSON" });
  await expect(record.locator("pre")).toHaveCount(0);
  await expect(record.getByText("native_id", { exact: true })).toBeVisible();
  await record.getByRole("button", { name: "Raw", exact: true }).click();
  await expect(record.locator("pre")).toContainText("training-packet-policy");
  await expect(record.locator("pre")).not.toContainText("rehearsal-notes");
  await eventData.getByRole("button", { name: "Close Event Data" }).click();
  await graph.getByRole("link", { name: "Open source extraction" }).click();
  await detail.getByRole("button", { name: "Event Data", exact: true }).click();
  await expect(record.getByRole("button", { name: /^inputs/ })).toBeVisible();
  await eventData.getByRole("button", { name: "Close Event Data" }).click();
  await page.goBack();
  await graph.getByRole("link", { name: "Previous version" }).click();
  await expect(
    detail.getByText(/Draft review notes stay internal/).first(),
  ).toBeVisible();
  await expect(graph.getByRole("link", { name: "Next version" })).toBeVisible();
  await graph.getByRole("link", { name: "Next version" }).click();
  await expect(graph.locator(".lineage-delta ins")).toContainText(
    "and the draft review notes",
  );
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
  await detail.getByText("Task caller", { exact: true }).click();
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
    detail.getByRole("heading", { name: "Memory snapshot" }),
  ).toBeVisible();
  await detail.getByRole("link", { name: "Lineage Graph" }).click();
  const state = detail.getByRole("region", { name: "Current state" });
  await expect(state.getByText("Known at snapshot")).toBeVisible();
  await state.getByRole("link", { name: "Open verified snapshot" }).click();
  await expect(
    detail.getByRole("heading", { name: "Memory snapshot" }),
  ).toBeVisible();
  await page.goto(url("event", "446aed3d-606d-4e8b-a0df-c1e45765f901", source));
  await detail.getByRole("link", { name: "Lineage Graph" }).click();
  await expect(state.getByText("Unknown.", { exact: true })).toBeVisible();
  await expect(
    state.getByRole("link", { name: "Open verified snapshot" }),
  ).toBeVisible();
});

test("follows a committed deletion to the failed memory call", async ({
  page,
}) => {
  const deletion = eventFixture.parse(partialDeletion.events[0]);
  await page.goto(url("event", deletion.event_id, source));
  await signIn(page);
  const detail = inspector(page);
  await detail
    .getByRole("link", { name: "Open failed or cancelled memory call" })
    .click();
  await expect(
    detail.getByText("The delete call failed.", { exact: false }),
  ).toBeVisible();
});

test("keeps the event and version navigable with an unavailable body", async ({
  page,
}) => {
  test.skip(process.env["MEMSCOPE_TEST_RELEASED"] !== "1");
  const detail = inspector(page);
  for (const [index, fixture] of [
    deletionObservations,
    snapshotObservations,
  ].entries()) {
    const event = eventFixture.parse(fixture.events[0]);
    await page.goto(url("event", event.event_id, source));
    if (index === 0) await signIn(page);
    await expect(detail.getByText("Content is unavailable.")).toBeVisible();
    await detail
      .getByRole("link", {
        name: index === 0 ? "Written version" : "Lineage Graph",
      })
      .click();
    await expect(
      detail.getByRole("heading", { name: "Observed version" }),
    ).toBeVisible();
    await expect(detail.getByText("Content is unavailable.")).toBeVisible();
  }
});
