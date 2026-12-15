import { expect, test } from "@playwright/test";
import { z } from "zod";
import observations from "../../../tests/contracts/observations.json" with { type: "json" };
import {
  credentials,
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
    page.getByRole("heading", { name: "Open the Workbench" }),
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
  const origin = credentials().baseUrl;
  const session = await page.request.get(`${origin}/v1/session`);
  expect(session.ok()).toBe(true);
  const { csrf_token } = z
    .object({ csrf_token: z.string() })
    .parse(await session.json());
  const revoked = await page.request.delete(`${origin}/v1/session`, {
    headers: { Origin: origin, "X-CSRF-Token": csrf_token },
  });
  expect(revoked.status()).toBe(204);
  await expect(page.getByLabel("Workbench access token")).toBeVisible();
  await expect(inspector(page)).toHaveCount(0);
  expect(new URL(page.url()).searchParams.has("id")).toBe(false);
});
