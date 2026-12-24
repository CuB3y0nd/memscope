import { expect, test } from "@playwright/test";
import runObservations from "../../../tests/contracts/run-observations.json" with { type: "json" };
import { journalEvent } from "../../src/journal/evidence/event";
import { eventFixture, execution, inspector, signIn, url } from "./workbench";

test.afterEach(async ({ page }) => {
  // A refresh can still be reading the event after the Inspector closes.
  await page.unrouteAll({ behavior: "wait" });
});

test("loads a captured attachment only on demand and never treats the text as markup", async ({
  page,
}) => {
  const event = eventFixture.parse(runObservations.events[0]);
  const eventPath = `**/v1/events/${execution}/${event.event_id}`;
  const seen: number[] = [];
  await page.route(eventPath, async (route) => {
    const response = await route.fetch();
    const event = journalEvent.parse(await response.json());
    const { observation } = event;
    if (observation.payload.kind !== "context_use")
      throw new Error("Missing recorded model request fixture");
    await route.fulfill({
      response,
      json: {
        ...event,
        observation: {
          ...observation,
          payload: {
            ...observation.payload,
            request: { status: "not_captured" },
          },
        },
        contents: [
          {
            field: "model_request",
            status: "partial",
            chunks: 3,
            received: 2,
            byte_length: "62",
          },
        ],
      },
    });
  });
  await page.route(`${eventPath}/content/model_request/*`, (route) => {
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
  await expect(detail.getByText("Model request", { exact: true })).toHaveCount(
    0,
  );
  await detail
    .getByText("Full recorded model request", { exact: true })
    .click();
  const content = page.getByRole("dialog", {
    name: "Full recorded model request",
  });
  await expect(
    content.getByText("<em>Observed 🌱</em>", { exact: true }),
  ).toBeVisible();
  await expect(content.locator("em")).toHaveCount(0);
  await expect(
    content.getByText("Capture incomplete. Received 2 of 3 parts.", {
      exact: true,
    }),
  ).toBeVisible();
  expect([...new Set(seen)]).toEqual([0]);
  await content.getByRole("button", { name: "Next part" }).click();
  await expect(content.getByRole("alert")).toHaveText(
    "The requested evidence is unavailable.",
  );
  expect([...new Set(seen)]).toEqual([0, 1]);
  await content.getByRole("button", { name: "Next part" }).click();
  await expect(
    content.getByText("Closing fragment", { exact: true }),
  ).toBeVisible();
  // Live query invalidation may reread the selected part between clicks.
  expect([...new Set(seen)]).toEqual([0, 1, 2]);
  await content
    .getByRole("button", { name: "Close Full recorded model request" })
    .click();
  await detail.getByRole("button", { name: "Close Inspector" }).click();
  await expect(page.getByText("Closing fragment", { exact: true })).toHaveCount(
    0,
  );
});
