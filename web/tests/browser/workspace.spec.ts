import { expect, test } from "@playwright/test";
import observations from "../../../tests/contracts/observations.json" with { type: "json" };
import {
  credentials,
  eventFixture,
  inspector,
  signIn,
  source,
  url,
} from "./workbench";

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
  await expect(detail).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 760 });
  await page.goBack();
  await expect(
    detail.getByRole("heading", { name: "Memory write" }),
  ).toBeVisible();
  await expect(detail).toHaveCount(1);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(391);
});
