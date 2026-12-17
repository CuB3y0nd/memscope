import { expect, test } from "@playwright/test";
import observations from "../../../tests/contracts/observations.json" with { type: "json" };
import { settings } from "../../src/journal/settings";
import {
  credentials,
  eventFixture,
  execution,
  inspector,
  signIn,
  source,
  url,
} from "./workbench";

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
  const homeHeading = await title.boundingBox();

  await page.getByRole("link", { name: "Browse activity" }).click();
  await expect(title).toHaveText("Recorded activity");
  await expect(
    page.getByRole("region", { name: "Recorded activity" }),
  ).toBeVisible();
  expect((await title.boundingBox())?.x).toBe(homeHeading?.x);
  await expect(findings).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Memory search" })).toHaveCount(
    0,
  );
  await expect(page.getByRole("tablist")).toHaveCount(0);

  await overview.click();
  await expect(title).toHaveText("Overview");
  const openSearch = page.getByRole("button", { name: "Search memory" });
  await openSearch.click();
  await expect(
    page.getByRole("button", { name: "Close memory search" }),
  ).toHaveAttribute("aria-expanded", "true");
  const lookup = page.getByRole("region", { name: "Memory search" });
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
  await expect(nav.getByRole("link", { name: "Setup" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  await expect(
    page.getByRole("heading", { name: "SDK activity" }),
  ).toBeVisible();
  await expect(page.getByText("SDK connection verified")).toBeVisible();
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
    page.getByRole("heading", { name: "Rules", exact: true }),
  ).toHaveCount(0);
  const runtime = page.getByRole("region", { name: "Diagnostics" });
  await expect(runtime.getByText("Storage", { exact: true })).toBeVisible();
  await expect(runtime.getByText("Reachable", { exact: true })).toBeVisible();
  await expect(runtime.getByText("Available", { exact: true })).toHaveCount(2);
  await expect(runtime.getByText("Unavailable", { exact: true })).toHaveCount(
    3,
  );
  await expect(runtime).toContainText(
    "View approved comparisons from a Finding",
  );
  await expect(runtime).toContainText("Investigations are manual");
  await expect(runtime).toContainText(
    "Repair approval, application, and rechecks are unavailable",
  );
  await expect(runtime.getByRole("button")).toHaveCount(0);
  await page.getByRole("link", { name: "Rules", exact: true }).click();
  await expect(nav.getByRole("link", { name: "Rules" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  await expect(
    page.getByRole("heading", { name: "Rules", exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("main")).toContainText(
    "No approved rules are available.",
  );
});

test("shows only authorized rules and clears stale status on denial", async ({
  page,
}) => {
  const ruleId = "acda4084-10be-4f6e-b8a0-d1bf3c21786d";
  let denied = false;
  await page.route("**/v1/settings", async (route) => {
    const response = await route.fetch();
    const deployment = settings.parse(await response.json());
    await route.fulfill({
      response,
      json: { ...deployment, findings: "available", rules: "available" },
    });
  });
  await page.route("**/v1/checks/approvals", (route) =>
    denied
      ? route.fulfill({ status: 403 })
      : route.fulfill({
          json: [
            {
              rule: { id: ruleId, revision: "1" },
              name: "completion_watch",
              source_id: execution,
              subject_kind: "task_result",
              parameter: null,
              mode: "continuous",
            },
          ],
        }),
  );
  await page.route(`**/v1/checks/approvals/${ruleId}/1`, (route) =>
    route.fulfill({
      json: {
        declaration:
          "rule completion_watch { on TaskResult as e; require e.payload.outcome == TaskOutcome.Completed; }",
        criteria: [],
      },
    }),
  );
  await page.goto(credentials().baseUrl);
  await signIn(page);
  await expect(
    page.getByText("No confirmed problems in this scope."),
  ).toBeVisible();
  await expect(page.getByText(/registered rule coverage/)).toHaveCount(0);
  await page.getByRole("link", { name: "Rules", exact: true }).click();
  const rules = page.getByRole("main");
  await expect(rules.getByRole("region", { name: "Binding" })).toContainText(
    "Continuous",
  );
  await expect(
    rules.getByRole("region", { name: "Specification" }),
  ).toContainText("rule completion_watch");

  denied = true;
  await page.reload();
  await expect(rules.getByRole("alert")).toHaveText(
    "This evidence is outside your access.",
  );
  await expect(rules).not.toContainText("rule completion_watch");
  await expect(rules.getByRole("region", { name: "Binding" })).toHaveCount(0);
});

test("shows one Inspector at desktop and narrow widths", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const first = eventFixture.parse(observations.events[0]);
  await page.goto(url("event", first.event_id, source));
  await signIn(page);
  const detail = inspector(page);
  await expect(
    detail.getByRole("heading", { name: "Memory write" }),
  ).toBeVisible();
  await expect(detail).toHaveCount(1);
  await page.setViewportSize({ width: 390, height: 760 });
  await page.reload();
  await expect(
    detail.getByRole("heading", { name: "Memory write" }),
  ).toBeVisible();
  await expect(detail).toHaveCount(1);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(391);
});
