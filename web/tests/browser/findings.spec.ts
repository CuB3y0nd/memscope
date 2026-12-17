import { expect, test } from "@playwright/test";
import extractionObservations from "../../../tests/contracts/extraction-observations.json" with { type: "json" };
import runObservations from "../../../tests/contracts/run-observations.json" with { type: "json" };
import {
  eventPage,
  journalEvent,
  type Event,
} from "../../src/journal/evidence/event";
import { findingPath } from "../../src/journal/evidence/finding";
import {
  credentials,
  eventFixture,
  execution,
  inspector,
  signIn,
  source,
} from "./workbench";

test("opens a persisted finding and its original independent check", async ({
  page,
}) => {
  test.skip(!process.env["MEMSCOPE_TEST_CHECK"]);
  await page.goto(credentials().baseUrl);
  await signIn(page);
  const title = "A task result conflicts with a rule";
  const inbox = page.getByRole("region", { name: "Findings" });
  await expect(inbox.getByRole("link", { name: title })).toHaveCount(1);
  await inbox.getByRole("link", { name: title }).click();
  const finding = new URL(page.url()).searchParams.get("finding");

  const summary = page.getByRole("region", { name: "Finding summary" });
  await expect(
    summary.getByRole("heading", { name: "Confirmed rule violation" }),
  ).toBeVisible();
  await summary.getByText("What was checked", { exact: true }).click();
  await expect(
    summary.getByText(/require event.payload.outcome/),
  ).toBeVisible();
  await summary.getByRole("link", { name: "See the evidence" }).click();
  const evidence = page.getByRole("region", { name: "Finding evidence" });
  await evidence.getByRole("link", { name: "Open check result" }).click();
  const detail = inspector(page);
  await expect(detail.getByRole("heading", { name: "Violated" })).toBeVisible();
  const checkEvent = detail.getByRole("link", { name: "Open observed event" });
  const checkSubject = new URL(
    (await checkEvent.getAttribute("href")) ?? "",
    page.url(),
  ).searchParams;
  expect(checkSubject.get("through")).toMatch(/^[1-9][0-9]*$/);

  const observedEvent = evidence.getByRole("link", {
    name: "Open checked observation",
  });
  const observedSubject = new URL(
    (await observedEvent.getAttribute("href")) ?? "",
    page.url(),
  ).searchParams;
  for (const field of ["kind", "id", "source", "through"]) {
    expect(observedSubject.get(field)).toBe(checkSubject.get(field));
  }
  await observedEvent.click();
  await expect(
    detail.getByRole("heading", { name: "Task result recorded" }),
  ).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: title })).toBeVisible();
  await expect(
    detail.getByRole("heading", { name: "Task result recorded" }),
  ).toBeVisible();

  await page.getByRole("tab", { name: "Evidence" }).focus();
  await page.keyboard.press("ArrowLeft");
  await expect(page.getByRole("tab", { name: "Summary" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(summary).toBeVisible();
  expect(new URL(page.url()).searchParams.get("finding")).toBe(finding);
  await expect(inbox).toHaveCount(0);
  await expect(detail).toHaveCount(0);
  await page.goBack();
  await expect(
    detail.getByRole("heading", { name: "Task result recorded" }),
  ).toBeVisible();
});

function writeFinding(write: Event) {
  return {
    id: write.observation.event_id,
    revision: "1",
    check_id: "browser-write-check",
    rule: { id: "browser-write-rule", revision: "1" },
    rule_name: "source_integrity",
    subject_kind: "mutation",
    has_comparison: false,
    subject: {
      source_id: write.source_id,
      event_id: write.observation.event_id,
    },
    through: write.position,
    checked_at: write.received_at,
  };
}

test("follows a Finding fixture to the original extraction stored in the Journal", async ({
  page,
  request,
}) => {
  const { baseUrl, token } = credentials();
  const original = eventFixture.parse(extractionObservations.events[0]);
  const write = eventFixture.parse(extractionObservations.events[1]);
  const headers = { Authorization: `Bearer ${token}` };
  const recorded = await request.get(
    `${baseUrl}/v1/events/${source}/${write.event_id}`,
    { headers },
  );
  expect(recorded.ok()).toBe(true);
  const headline = "The write added an unsupported locker location.";
  const rationale = "The user only described moving the notebook.";
  const explanation = {
    reason: `${headline}\n${rationale}`,
    write_excerpt: "east locker",
    source_excerpt: { slot: 4, text: "moved my notebook" },
  };
  const finding = writeFinding(journalEvent.parse(await recorded.json()));
  const selection = findingPath(finding);

  // Fixture only the Finding projection. The signed-in Workbench reads the
  // immutable write and extraction from the disposable Journal.
  await page.route("**/v1/findings", (route) =>
    route.fulfill({
      json: {
        findings: [{ ...finding, summary: explanation.reason }],
        truncated: false,
      },
    }),
  );
  await page.route(`**/v1/findings/${selection}`, (route) =>
    route.fulfill({ json: { finding, current: true, explanation } }),
  );
  const memoryUsePath = `**/v1/findings/${selection}/memory-use`;
  await page.route(memoryUsePath, (route) =>
    route.fulfill({ contentType: "application/json", body: "null" }),
  );
  await page.addInitScript(() => {
    const BrowserEventSource = window.EventSource;
    // Use the production listener with a controlled change notice. The
    // PostgreSQL acceptance checks the commit notification separately.
    window.EventSource = class extends BrowserEventSource {
      constructor(url: string | URL, options?: EventSourceInit) {
        super(url, options);
        if (url === "/v1/updates") {
          window.addEventListener(
            "finding-use-committed",
            () => this.dispatchEvent(new Event("changed")),
            { once: true },
          );
        }
      }
    };
  });
  await page.goto(baseUrl);
  await signIn(page);
  const inbox = page.getByRole("region", { name: "Findings" });
  const listed = inbox.getByRole("link", { name: headline, exact: true });
  const search = inbox.getByRole("searchbox", { name: "Search findings" });
  await expect(listed).toBeVisible();
  await expect(inbox.getByText(rationale)).toHaveCount(0);
  await search.fill("unrelated");
  await expect(listed).toHaveCount(0);
  await search.fill("LOCKER");
  await listed.click();
  const title = page.getByRole("heading", { level: 1, name: headline });
  await expect(title).toBeVisible();
  const summary = page.getByRole("region", { name: "Finding summary" });
  await expect(summary.getByText(rationale)).toBeVisible();
  await expect(
    summary
      .getByRole("region", { name: "Why this was flagged" })
      .getByText(headline),
  ).toHaveCount(0);
  const comparison = summary.getByRole("region", { name: "Source and memory" });
  await expect(comparison.locator("mark")).toHaveText([
    "moved my notebook",
    "east locker",
  ]);
  const memoryUse = summary.getByRole("region", {
    name: "Use in a model request",
  });
  await expect(
    memoryUse.getByText("No verified use is available for this finding."),
  ).toBeVisible();
  const context = eventFixture.parse(runObservations.events[0]);
  const recordedContext = await request.get(
    `${baseUrl}/v1/events/${execution}/${context.event_id}`,
    { headers },
  );
  expect(recordedContext.ok()).toBe(true);
  const { position } = journalEvent.parse(await recordedContext.json());
  await page.unroute(memoryUsePath);
  await page.route(memoryUsePath, (route) =>
    route.fulfill({
      json: {
        context: { source_id: execution, event_id: context.event_id },
        through: position,
      },
    }),
  );
  await page.evaluate(() =>
    window.dispatchEvent(new Event("finding-use-committed")),
  );
  await expect(
    memoryUse.getByText("This memory version was sent to a model."),
  ).toBeVisible();
  await memoryUse.getByRole("link", { name: "Open model request" }).click();
  expect(new URL(page.url()).searchParams.get("through")).toBe(position);
  const detail = inspector(page);
  await expect(
    detail.getByRole("heading", { name: /Model context recorded/ }),
  ).toBeVisible();
  await page.getByRole("tab", { name: "Evidence" }).click();
  await expect(title).toBeVisible();
  const evidence = page.getByRole("region", { name: "Finding evidence" });
  await expect(evidence.getByText(rationale)).toHaveCount(0);
  await expect(evidence.locator("mark")).toHaveCount(0);
  await expect(evidence).not.toContainText(
    "The notebook is in the east locker.",
  );
  await evidence.getByRole("link", { name: "Open recorded write" }).click();
  await expect(
    detail.getByText("The notebook is in the east locker.", { exact: true }),
  ).toBeVisible();
  await evidence
    .getByRole("link", { name: "Open original extraction" })
    .click();
  const selected = new URL(page.url()).searchParams;
  expect(selected.get("id")).toBe(original.event_id);
  expect(selected.get("source")).toBe(source);
  expect(selected.get("through")).toBe(finding.through);
  expect(selected.get("finding")).toBe(selection);
  await expect(
    detail.getByRole("heading", { name: "New messages" }),
  ).toBeVisible();
  await expect(
    detail.getByRole("heading", { name: "Confirmed writes" }),
  ).toHaveCount(0);
  await expect(
    detail.getByText("I moved my notebook to the east locker.", {
      exact: true,
    }),
  ).toBeVisible();
  await page.reload();
  await expect(
    detail.getByText("Extraction model response", { exact: true }),
  ).toBeVisible();

  const activity = await request.get(`${baseUrl}/v1/events?limit=100`, {
    headers,
  });
  expect(activity.ok()).toBe(true);
  const lateWrite = eventPage
    .parse(await activity.json())
    .events.find(
      ({ observation }) =>
        observation.session_id === "late-extraction" &&
        observation.payload.kind === "mutation",
    );
  if (!lateWrite)
    throw new Error("The Journal is missing the late extraction fixture");
  const historical = writeFinding(lateWrite);
  const historicalSelection = findingPath(historical);
  await page.route(`**/v1/findings/${historicalSelection}`, (route) =>
    route.fulfill({
      json: { finding: historical, current: false, explanation: null },
    }),
  );
  const params = new URLSearchParams({
    view: "evidence",
    finding: historicalSelection,
  });
  await page.goto(`${baseUrl}/workbench?${params.toString()}`);
  await expect(
    evidence.getByText("This extraction arrived after the original check."),
  ).toBeVisible();
  await expect(
    evidence.getByRole("link", { name: "Open original extraction" }),
  ).toHaveCount(0);
  await evidence.getByRole("link", { name: "Open recorded write" }).click();
  await expect(
    detail.getByRole("heading", { name: "Memory write" }),
  ).toBeVisible();
  await expect(
    detail.getByRole("link", { name: "Open extraction" }),
  ).toHaveCount(0);
});
