import { expect, test } from "@playwright/test";
import observations from "../../../tests/contracts/observations.json" with { type: "json" };
import { eventPage } from "../../src/journal/evidence/event";
import { settings } from "../../src/journal/settings";
import {
  chooseOption,
  credentials,
  completionDefinition,
  enableChangeNotice,
  eventFixture,
  execution,
  inspector,
  signIn,
  source,
  url,
} from "./workbench";

test("lists memory operations separately from tasks and snapshot evidence", async ({
  page,
}) => {
  const { baseUrl } = credentials();
  await page.goto(`${baseUrl}/traces`);
  await signIn(page);
  const navigation = page.getByRole("navigation", { name: "Trace views" });
  const globalNavigation = page.getByRole("navigation", { name: "Workbench" });
  await expect(
    globalNavigation.getByRole("link", { name: "Traces" }),
  ).toHaveAttribute("aria-current", "page");
  await expect(navigation.getByRole("link", { name: "Tasks" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  await expect(
    page.getByRole("region", { name: "Recorded tasks" }),
  ).toBeVisible();
  await expect(page.getByRole("form", { name: "Memory search" })).toHaveCount(
    0,
  );

  const unfiltered = await page.request.get(`${baseUrl}/v1/events?limit=100`);
  const { events } = eventPage.parse(await unfiltered.json());
  const snapshot = events.find(
    ({ observation }) => observation.payload.kind === "state_observed",
  );
  if (!snapshot) throw new Error("Fixture is missing a snapshot");
  await navigation.getByRole("link", { name: "Memory Activity" }).click();
  const activity = page.getByRole("region", { name: "Recorded activity" });
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Traces");
  await expect(
    navigation.getByRole("link", { name: "Memory Activity" }),
  ).toHaveAttribute("aria-current", "page");
  await expect(activity.getByRole("listitem").first()).toBeVisible();
  await expect(
    activity.getByRole("link", { name: "Memory snapshot" }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("region", { name: "Recorded tasks" }),
  ).toHaveCount(0);
  await page.goto(
    url("event", snapshot.observation.event_id, snapshot.source_id),
  );
  await expect(
    inspector(page).getByRole("heading", { name: "Memory snapshot" }),
  ).toBeVisible();
});

test("focuses a saved observation and pages through recent observations", async ({
  page,
}) => {
  const { baseUrl } = credentials();
  await page.setViewportSize({ width: 1280, height: 700 });
  await page.goto(baseUrl);
  await signIn(page);
  const activityRead = () =>
    page.waitForResponse((response) => {
      const path = new URL(response.url());
      return (
        path.pathname === "/v1/events" &&
        path.searchParams.get("include_snapshots") === "false" &&
        response.ok()
      );
    });
  const initialRead = activityRead();
  await page.goto(`${baseUrl}/traces?trace=memory`);
  const recentLimit = Number(
    new URL((await initialRead).url()).searchParams.get("limit"),
  );
  const largerRead = activityRead();
  await page.setViewportSize({ width: 1280, height: 1000 });
  const largerLimit = Number(
    new URL((await largerRead).url()).searchParams.get("limit"),
  );
  expect(largerLimit).toBeGreaterThan(recentLimit);
  await page.setViewportSize({ width: 1280, height: 700 });
  const response = await page.request.get(
    `${baseUrl}/v1/events?include_snapshots=false&limit=100`,
  );
  const { events } = eventPage.parse(await response.json());
  const linked = events
    .slice(recentLimit)
    .find(({ observation }) => observation.payload.kind === "mutation");
  expect(linked).toBeDefined();
  if (!linked) throw new Error("Fixture is missing an older write.");
  const args = new URLSearchParams({
    view: "activity",
    observation: linked.observation.event_id,
    observationSource: linked.source_id,
  });

  await page.goto(`${baseUrl}/workbench?${args.toString()}`);
  const pinned = page
    .getByRole("listitem")
    .filter({ hasText: "Linked observation" });
  await expect(pinned).toHaveAttribute("aria-current", "true");
  await expect(pinned).toBeFocused();
  await expect(inspector(page)).toHaveCount(0);
  const pages = page.getByRole("navigation", { name: "Observation pages" });
  const previous = pages.getByRole("button", { name: "Previous page" });
  const next = pages.getByRole("button", { name: "Next page" });
  const [bar, before, number, after] = await Promise.all([
    pages.boundingBox(),
    previous.boundingBox(),
    pages.getByRole("status").boundingBox(),
    next.boundingBox(),
  ]);
  if (!bar || !before || !number || !after)
    throw new Error("Pagination is incomplete");
  expect(
    Math.abs(number.x + number.width / 2 - (bar.x + bar.width / 2)),
  ).toBeLessThanOrEqual(1);
  expect(before.x + before.width).toBeLessThan(number.x);
  expect(after.x).toBeGreaterThan(number.x + number.width);
  await expect(previous).toBeDisabled();
  await next.click();
  await expect(pages.getByText("Page 2", { exact: true })).toBeVisible();
  await expect(pinned).toHaveCount(0);
  await previous.click();
  await expect(pages.getByText("Page 1", { exact: true })).toBeVisible();
  await expect(pinned).toBeVisible();
});

test("browses activity and literal memory search from the Overview", async ({
  page,
}) => {
  await page.goto(credentials().baseUrl);
  await signIn(page);
  const nav = page.getByRole("navigation", { name: "Workbench" });
  const overview = nav.getByRole("link", { name: "Overview" });
  await expect(overview).toHaveAttribute("aria-current", "page");
  const title = page.getByRole("heading", { level: 1 });
  const findings = page.getByRole("region", { name: "Findings" });
  await expect(title).toHaveText("Overview");
  await expect(findings).toBeVisible();
  const recent = page.getByRole("region", { name: "Recent tasks" });
  await expect(
    recent
      .getByText(/^(completed|failed|cancelled|no recorded result)$/i)
      .first(),
  ).toBeVisible();
  const left = await findings.boundingBox();
  const right = await recent.boundingBox();
  if (!left || !right) throw new Error("Overview widgets are missing");
  expect(
    Math.max(right.x - left.x - left.width, right.y - left.y - left.height),
  ).toBeGreaterThan(0);
  await expect(page.getByRole("form", { name: "Memory search" })).toHaveCount(
    0,
  );
  await expect(
    page.getByRole("region", { name: "Trigger", exact: true }),
  ).toHaveCount(0);
  const homeHeading = await title.boundingBox();

  await page.getByRole("link", { name: "Browse activity" }).click();
  await expect(title).toHaveText("Traces");
  await expect(
    page.getByRole("region", { name: "Recorded activity" }),
  ).toBeVisible();
  expect((await title.boundingBox())?.x).toBe(homeHeading?.x);
  await expect(findings).toHaveCount(0);
  const lookup = page.getByRole("form", { name: "Memory search" });
  await lookup.getByLabel("Search recorded memory").fill(" WEST ");
  const [read] = await Promise.all([
    page.waitForRequest((request) =>
      request.url().endsWith("/v1/memories/search"),
    ),
    lookup.getByRole("button", { name: "Search", exact: true }).click(),
  ]);
  expect(read.method()).toBe("POST");
  expect(read.postData()).toBe(JSON.stringify({ query: " WEST " }));
  expect(read.headers()["authorization"]).toBeUndefined();
  expect(page.url()).not.toContain("WEST");
  const matches = page.getByRole("region", { name: "Memory search results" });
  await expect(matches.locator("mark").first()).toHaveText("west");
  await matches.getByRole("link", { name: "Lineage Graph" }).first().click();
  await expect(
    inspector(page).getByRole("heading", { name: "Observed version" }),
  ).toBeVisible();

  await lookup.getByLabel("Search recorded memory").clear();
  await expect(
    page.getByRole("region", { name: "Recorded activity" }),
  ).toBeVisible();
  await expect(matches).toHaveCount(0);

  await page.getByRole("link", { name: "Settings" }).click();
  await expect(nav.getByRole("link", { name: "Settings" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  const connection = page.getByRole("region", { name: "SDK Connection" });
  await expect(
    connection.getByRole("heading", { name: "Memory Backend" }),
  ).toBeVisible();
  await expect(
    connection.getByRole("heading", { name: "Agent Execution" }),
  ).toBeVisible();
  await expect(
    connection.getByText("Connection confirmed", { exact: true }).first(),
  ).toBeVisible();
  await expect(connection.getByText("Capture gaps reported")).toBeVisible();
  const gapSource = connection
    .locator(".settings-panel-row")
    .filter({ hasText: "Capture gaps reported" });
  await gapSource
    .getByRole("button", { name: /View .* capture reports?/ })
    .click();
  const reports = page.getByRole("dialog", { name: /Capture$/ });
  await expect(reports.getByText("Capture queue was full")).toBeVisible();
  await reports.getByRole("button", { name: /Close .*Capture/ }).click();
  const runtime = page.getByRole("region", { name: "Diagnostics" });
  await expect(runtime.getByText("Storage", { exact: true })).toBeVisible();
  await expect(runtime.getByText("Reachable", { exact: true })).toBeVisible();
  await expect(
    runtime.getByText("Local operator only", { exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Trigger", exact: true }).click();
  await expect(nav.getByRole("link", { name: "Trigger" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  await expect(
    page.getByRole("heading", { name: "Trigger", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "No approved checks yet" }),
  ).toBeVisible();
});

test("shows only authorized checks and clears stale status on denial", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1920, height: 900 });
  const checkId = "acda4084-10be-4f6e-b8a0-d1bf3c21786d";
  let denied = false;
  await page.route("**/v1/settings", async (route) => {
    const response = await route.fetch();
    const deployment = settings.parse(await response.json());
    await route.fulfill({
      response,
      json: { ...deployment, findings: "available", checks: "available" },
    });
  });
  await page.route("**/v1/checks/approvals", (route) =>
    denied
      ? route.fulfill({ status: 403 })
      : route.fulfill({
          json: [
            {
              check: { id: checkId, revision: "1" },
              name: "completion_watch",
              source_id: execution,
              subject_kind: "task_result",
              requires_reference: false,
              mode: "continuous",
            },
          ],
        }),
  );
  await page.route(`**/v1/checks/approvals/${checkId}/1`, (route) =>
    route.fulfill({
      json: completionDefinition,
    }),
  );
  await page.goto(credentials().baseUrl);
  await signIn(page);
  await page
    .getByRole("link", { name: "Findings", exact: true })
    .first()
    .click();
  await expect(page.getByText("No findings yet.")).toBeVisible();
  await expect(page.getByText(/registered check coverage/)).toHaveCount(0);
  await page.getByRole("link", { name: "Trigger", exact: true }).click();
  const checks = page.getByRole("main");
  const index = checks.getByRole("list", { name: "Approved checks" });
  await expect(
    index.getByRole("link", { name: /completion_watch/ }),
  ).toContainText("Automatic");
  const views = checks.getByRole("navigation", { name: "Trigger views" });
  const outstanding = views.getByRole("link", { name: "Outstanding checks" });
  await outstanding.click();
  await expect(outstanding).toHaveAttribute("aria-current", "page");
  await expect(index).toHaveCount(0);
  await expect(
    checks.getByRole("region", { name: "Outstanding checks" }),
  ).toBeVisible();
  await views.getByRole("link", { name: "Approved checks" }).click();
  await index.getByRole("link", { name: /completion_watch/ }).click();
  await expect(checks.getByRole("region", { name: "Triggers" })).toContainText(
    "On matching task results after approval",
  );
  await expect(
    checks.getByRole("region", { name: "Check question" }),
  ).toContainText(completionDefinition.statement);

  denied = true;
  await page.reload();
  await expect(checks.getByRole("alert")).toHaveText(
    "This evidence is outside your access.",
  );
  await expect(checks).not.toContainText(completionDefinition.statement);
  await expect(checks.getByRole("region", { name: "Triggers" })).toHaveCount(0);
});

test("separates pending checks from gaps on the same event ID at another source", async ({
  page,
}) => {
  const observation = observations.events[0];
  const { event_id } = eventFixture.parse(observation);
  const item = {
    check: { id: "approved", revision: "1" },
    through: "1",
    age_seconds: "17",
  };
  await page.route("**/v1/checks/pending", (route) =>
    route.fulfill({
      json: {
        items: [
          { ...item, subject: { source_id: source, event_id }, check_id: null },
          {
            ...item,
            subject: { source_id: execution, event_id },
            check_id: "unrelated",
          },
        ],
        truncated: false,
      },
    }),
  );
  await page.route("**/v1/events?*", (route) =>
    route.fulfill({
      json: {
        events: [
          {
            source_id: source,
            position: "1",
            received_at: "2026-10-07 13:00:00",
            observation,
            recall_versions: [],
          },
        ],
        through: "1",
        next_cursor: null,
      },
    }),
  );
  await page.goto(credentials().baseUrl);
  await signIn(page);
  await expect(
    page.getByRole("link", {
      name: /Checks Waiting/,
    }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Browse activity" }).click();
  await page
    .getByRole("listitem")
    .getByRole("link", { name: "1 pending", exact: true })
    .click();
  await expect(
    page.getByRole("region", { name: "Checks for this recording" }),
  ).toContainText("1 pending · 0 inconclusive");
  await page.getByRole("link", { name: "All outstanding checks" }).click();
  await expect(
    page.getByRole("region", { name: "Outstanding checks" }),
  ).toContainText("1 pending · 1 inconclusive");
});

test("identifies inconclusive checks by the recorded memory", async ({
  page,
}) => {
  const { baseUrl } = credentials();
  const check = { id: "integrity", revision: "1" };
  const write = observations.events.find(
    (event) => event.payload.kind === "mutation",
  );
  if (!write) throw new Error("Fixture is missing a write");
  const memories = [
    "The signed receipt confirmed the number of crates.",
    "The transport provider declined the surcharge.",
  ];
  const items = memories.map((_, index) => ({
    check,
    check_id: `review-${String(index)}`,
    subject: { source_id: source, event_id: crypto.randomUUID() },
    through: "3",
    age_seconds: "17",
  }));
  await page.route("**/v1/checks/approvals", (route) =>
    route.fulfill({
      json: [
        {
          check,
          name: "Memory integrity",
          source_id: source,
          subject_kind: "mutation",
          requires_reference: false,
          mode: "continuous",
        },
      ],
    }),
  );
  await page.route("**/v1/checks/pending", (route) =>
    route.fulfill({ json: { items, truncated: false } }),
  );
  for (const [index, item] of items.entries()) {
    const { event_id } = item.subject;
    await page.route(`**/v1/events/${source}/${event_id}`, (route) =>
      route.fulfill({
        json: {
          source_id: source,
          position: "1",
          received_at: "2026-10-07 13:00:00",
          observation: {
            ...write,
            event_id,
            payload: { ...write.payload, text: memories[index] },
          },
          recall_versions: [],
        },
      }),
    );
  }
  await page.goto(`${baseUrl}/checks?queue=true`);
  await signIn(page);
  const queue = page.getByRole("list", { name: "Outstanding checks" });
  for (const memory of memories) {
    const row = queue.getByRole("listitem").filter({ hasText: memory });
    await expect(row.getByRole("heading")).toHaveText(memory);
    await expect(row).toContainText("Inconclusive · Memory integrity");
    await expect(
      row.getByRole("link", { name: "Open check result" }),
    ).toBeVisible();
  }
});

test("shows desktop destinations and opens mobile navigation on demand", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`${credentials().baseUrl}/workbench`);
  await signIn(page);
  const navigation = page.getByRole("navigation", { name: "Workbench" });
  await expect(
    navigation.getByRole("link", { name: "Settings" }),
  ).toBeVisible();
  await expect(
    navigation.getByRole("button", { name: "Sign out" }),
  ).toBeVisible();

  await page.setViewportSize({ width: 390, height: 760 });
  const menu = page.getByRole("button", { name: "Open navigation menu" });
  await expect(navigation).toBeHidden();
  await menu.press("Enter");
  await expect(page.getByRole("dialog", { name: "Menu" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(menu).toBeFocused();
  await menu.click();
  await navigation.getByRole("link", { name: "Traces" }).click();
  await expect(
    page.getByRole("region", { name: "Recorded tasks" }),
  ).toBeVisible();
  await expect(page.getByRole("dialog", { name: "Menu" })).toHaveCount(0);
  await menu.click();
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(
    navigation.getByRole("link", { name: "Traces" }),
  ).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("dialog", { name: "Menu" })).toHaveCount(0);
});

test("uses the whole activity pane when the Inspector is closed", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1920, height: 900 });
  const first = eventFixture.parse(observations.events[0]);
  await page.goto(url("event", first.event_id, source));
  await signIn(page);
  const detail = inspector(page);
  const write = detail.getByRole("heading", { name: "Memory write" });
  await expect(write).toBeVisible();
  await expect(detail).toHaveCount(1);
  const sidebar = page.getByRole("banner");
  expect((await sidebar.boundingBox())?.x).toBe(0);
  const evidence = detail.getByRole("region", {
    name: "Memory write evidence",
  });
  await expect(evidence).toBeVisible();
  const activity = page.getByRole("region", { name: "Recorded activity" });
  const views = page.getByRole("navigation", { name: "Trace views" });
  await expect(activity).toBeVisible();
  await expect(
    page.getByRole("dialog", { name: "Evidence Inspector" }),
  ).toHaveCount(0);
  for (const width of [1920, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    await expect(write).toBeVisible();
    await expect(activity).toBeVisible();
    const close = detail.getByRole("button", { name: "Close Inspector" });
    const openPanel = await detail.boundingBox();
    const openList = await activity.boundingBox();
    const openViews = await views.boundingBox();
    expect(openPanel?.y).toBeGreaterThan(
      (openViews?.y ?? 0) + (openViews?.height ?? 0),
    );
    expect((openPanel?.y ?? 0) + (openPanel?.height ?? 0)).toBeCloseTo(900);
    const occupiedWidth = await page.evaluate(
      () => document.documentElement.clientWidth,
    );
    expect(openPanel?.x).toBeGreaterThan(
      (openList?.x ?? 0) + (openList?.width ?? 0),
    );
    expect(
      occupiedWidth - ((openPanel?.x ?? 0) + (openPanel?.width ?? 0)),
    ).toBeCloseTo(0);
    expect(
      occupiedWidth - ((openViews?.x ?? 0) + (openViews?.width ?? 0)),
    ).toBeLessThanOrEqual(24);

    await close.click();
    await expect(detail).toHaveCount(0);
    const closedList = await activity.boundingBox();
    expect(closedList?.x).toBe(openList?.x);
    expect(closedList?.width).toBeGreaterThan(openList?.width ?? 0);
    expect(
      occupiedWidth - ((closedList?.x ?? 0) + (closedList?.width ?? 0)),
    ).toBeLessThanOrEqual(26);
    expect(await views.boundingBox()).toEqual(openViews);
    await page.goto(url("event", first.event_id, source));
  }
  await page.setViewportSize({ width: 390, height: 760 });
  await page.reload();
  await expect(write).toBeVisible();
  await expect(detail).toHaveCount(1);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(391);
  await expect(
    page.getByRole("dialog", { name: "Evidence Inspector" }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Open navigation menu" }),
  ).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(detail).toHaveCount(0);
  await expect(
    page.getByRole("heading", { level: 1, name: "Traces" }),
  ).toBeFocused();
  const mobileViews = await views.boundingBox();
  expect(
    390 - ((mobileViews?.x ?? 0) + (mobileViews?.width ?? 0)),
  ).toBeLessThanOrEqual(17);
});

test("keeps findings without a published comparison in the inbox", async ({
  page,
}) => {
  let repairOffered = false;
  await enableChangeNotice(page);
  await page.route("**/v1/findings/finding-1/1/experiments", (route) =>
    route.fulfill({
      json: {
        truncated: false,
        experiments: [
          {
            reference: {
              id: "00000000-0000-4000-8000-000000000001",
              revision: "1",
            },
            goal: "recovery",
            outcome: "passed",
            control: null,
            treatment: null,
            ...(repairOffered
              ? {
                  repair_offer: {
                    target_id: "00000000-0000-4000-8000-000000000002",
                    target_label: "Independent copy",
                    declined: false,
                  },
                }
              : {}),
          },
        ],
      },
    }),
  );
  const stories = [
    "Wrong day",
    "Refund status changed",
    "Window omitted",
    "Waiver misattributed",
  ];
  const unresolved = {
    check_id: "undetermined-check",
    check: { id: "approval", revision: "1" },
    check_name: "Source fidelity",
    subject: { source_id: source, event_id: "unverified-write" },
    outcome: "inconclusive",
    requirements: [null],
    checked_at: "2026-02-17T00:00:00Z",
    through: "42",
    method: "independent_review",
    method_version: 1,
    input: null,
    gaps: ["The independent review could not decide the check."],
    uncertainty: {
      headline: "Collection Site Unclear",
      explanation: "The source names the yard without identifying the gate.",
      stored_excerpt: "Collect at the north gate.",
      source_excerpts: ["Pick up from the yard."],
    },
  };
  await page.route("**/v1/checks/undetermined-check", (route) =>
    route.fulfill({ json: unresolved }),
  );
  await page.route("**/v1/findings/inbox**", (route) =>
    route.fulfill({
      json: new URL(route.request().url()).searchParams.has("after")
        ? {
            items: [
              {
                kind: "inconclusive",
                check: unresolved,
                preview: "Unverified collection",
              },
            ],
            next: null,
          }
        : {
            next: "check-4",
            items: stories.map((summary, index) => ({
              kind: "violation",
              entry: {
                id: `finding-${String(index + 1)}`,
                revision: String(index + 1),
                check_id: `check-${String(index + 1)}`,
                check: { id: "approval", revision: "1" },
                check_name: "Source fidelity",
                subject_kind: "mutation",
                investigation:
                  index === 3
                    ? {
                        stage: "stopped",
                        reasons: ["treatment_state_undetermined"],
                      }
                    : null,
                has_comparison: index === 0,
                subject: {
                  source_id: source,
                  event_id: `00000000-0000-4000-8000-00000000000${String(index + 1)}`,
                },
                through: "42",
                checked_at: "2026-02-17T00:00:00Z",
                summary,
              },
            })),
          },
    }),
  );
  await page.goto(`${credentials().baseUrl}/findings`);
  await signIn(page);
  const findings = page.getByRole("region", { name: "Findings" });
  await expect(findings.getByRole("table").locator("tbody tr")).toHaveCount(4);
  for (const title of stories) {
    await expect(
      findings.getByRole("link", { name: title, exact: true }),
    ).toBeVisible();
  }
  await expect(
    findings.getByRole("link", { name: /open comparison for Wrong day/ }),
  ).toHaveCount(1);
  await expect(
    findings.getByText("Comparison ready", { exact: true }),
  ).toBeVisible();
  repairOffered = true;
  await page.evaluate(() => window.dispatchEvent(new Event("journal-commit")));
  await expect(
    findings.getByRole("link", { name: /Awaiting approval: open comparison/ }),
  ).toBeVisible();
  const status = findings.getByRole("combobox", { name: "Filter by status" });
  await status.press("Enter");
  await expect(page.getByRole("listbox")).toBeVisible();
  await page
    .getByRole("option", { name: "Awaiting approval", exact: true })
    .press("Enter");
  await expect(status).toBeFocused();
  await expect(findings.getByRole("table").locator("tbody tr")).toHaveCount(1);
  await findings.getByLabel("Search findings").fill("refund");
  await expect(findings.getByRole("status")).toHaveText(
    "No matches in the checks loaded so far.",
  );
  await chooseOption(status, "All statuses");
  await findings.getByLabel("Search findings").clear();
  await expect(findings.getByRole("table").locator("tbody tr")).toHaveCount(4);
  await findings.getByRole("button", { name: "More results" }).click();
  await expect(findings.getByRole("table").locator("tbody tr")).toHaveCount(5);
  await chooseOption(status, "Inconclusive");
  await expect(findings.getByRole("table").locator("tbody tr")).toHaveCount(2);
  await expect(
    findings.getByText("Check inconclusive", { exact: true }),
  ).toBeVisible();
  await expect(
    findings.getByText("Repair inconclusive", { exact: true }),
  ).toBeVisible();
  await expect(
    findings.getByText("Collection Site Unclear", { exact: true }),
  ).toBeVisible();
  await expect(
    findings.getByRole("link", { name: "Collection Site Unclear" }),
  ).toHaveCount(0);
  await expect(findings.getByText("Unverified collection")).toHaveCount(0);
  const checkRow = findings
    .getByRole("row")
    .filter({ hasText: "Collection Site Unclear" });
  const checkTitle = checkRow.getByRole("button", {
    name: "Collection Site Unclear",
  });
  const checkStatus = checkRow.getByText("Check inconclusive");
  await checkTitle.hover();
  await expect(checkTitle).toHaveCSS("text-decoration-line", "underline");
  await checkStatus.hover();
  await expect(checkTitle).toHaveCSS("text-decoration-line", "none");
  await checkStatus.click();
  await expect(
    inspector(page).getByRole("heading", { name: "Inconclusive", exact: true }),
  ).toBeVisible();
  await expect(
    inspector(page).getByText(unresolved.uncertainty.explanation),
  ).toBeVisible();
  await expect(
    inspector(page).getByText(unresolved.uncertainty.stored_excerpt),
  ).toBeVisible();
  await expect(
    inspector(page).getByText("Pick up from the yard."),
  ).toBeVisible();
  await inspector(page)
    .getByRole("button", { name: "Close Inspector" })
    .click();
  await checkTitle.press("Enter");
  await expect(
    inspector(page).getByText("Pick up from the yard."),
  ).toBeVisible();
});
