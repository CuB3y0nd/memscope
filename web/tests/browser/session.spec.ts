import { expect, test } from "@playwright/test";
import observations from "../../../tests/contracts/observations.json" with { type: "json" };
import {
  eventFixture,
  execution,
  inspector,
  signIn,
  source,
  url,
} from "./workbench";

test("denies bad access, retains an HttpOnly session after reload, and signs out", async ({
  page,
}) => {
  const first = eventFixture.parse(observations.events[0]);
  await page.goto(url("event", first.event_id, source));
  await signIn(page, "incorrect-local-token");
  await expect(page.getByRole("alert")).toHaveText(
    "The Journal rejected this access token.",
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
  await expect(page.getByLabel("Workbench access token")).toBeVisible();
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
  await expect(page.getByLabel("Workbench access token")).toBeVisible();
  await expect(inspector(page)).toHaveCount(0);
  expect(new URL(page.url()).searchParams.has("id")).toBe(false);
});
