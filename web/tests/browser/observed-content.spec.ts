import { expect, test, type Page } from "@playwright/test";

const token = "chunked-content-fixture-token";

async function openJournal(page: Page, route: string) {
  const baseUrl = process.env["MEMSCOPE_URL"];
  if (!baseUrl)
    throw new Error("Run the browser suite with ./scripts/check browser");
  await page.goto(`${baseUrl}/#/${route}`);
  await page.getByLabel("Workbench read token").fill(token);
  await page.getByRole("button", { name: "Open Journal" }).click();
}

test("opens authorized parts on demand and distinguishes a missing context part", async ({
  page,
}) => {
  const requests: string[] = [];
  const outputParts = ['{"answer":"Heading ', '正文"}'];
  await page.route("**/v1/runs/execution/run", (route) =>
    route.fulfill({
      json: {
        source_id: "execution",
        run_id: "run",
        session_id: "session",
        start: null,
        context: {
          event_id: "request",
          fragment: null,
          retrieval: null,
          contents: [
            {
              field: "model_context",
              status: "partial",
              chunks: 3,
              received: 2,
              byte_length: "29",
            },
          ],
        },
        result: {
          event_id: "result",
          outcome: "completed",
          model: null,
          output: null,
          contents: [
            {
              field: "task_output",
              status: "available",
              chunks: 2,
              received: 2,
              byte_length: "27",
            },
          ],
        },
        recalls: { searches: [], truncated: false },
      },
    }),
  );
  await page.route("**/v1/events/execution/**/content/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    expect(route.request().headers()["authorization"]).toBe(`Bearer ${token}`);
    requests.push(path);
    const index = Number(path.split("/").at(-1));
    if (path.includes("/result/")) {
      await route.fulfill({ json: { index, text: outputParts[index] } });
    } else if (index === 1) {
      await route.fulfill({ status: 404, json: { error: "not_found" } });
    } else {
      await route.fulfill({
        json: { index, text: index === 0 ? "First context" : "Last context" },
      });
    }
  });

  await openJournal(page, "runs/execution/run");
  const context = page.locator("section").filter({
    has: page.getByRole("heading", { name: "Recorded model context" }),
  });
  const result = page.locator("section").filter({
    has: page.getByRole("heading", { name: "Recorded task result" }),
  });
  await expect(result.getByText("completed", { exact: true })).toBeVisible();
  await expect(context.getByText("Capture incomplete")).toBeVisible();
  expect(requests).toEqual([]);

  await result.getByText("Read task output").click();
  await expect(result.locator("pre > code")).toHaveText(outputParts[0] ?? "");
  await result.getByRole("button", { name: "Next part" }).click();
  await expect(result.locator("pre > code")).toHaveText(outputParts[1] ?? "");
  await expect(
    result.getByRole("button", { name: "Next part" }),
  ).toBeDisabled();
  await result.getByText("Read task output").click();
  await expect(result.locator("pre > code")).toHaveCount(0);

  await context.getByText("Read model context").click();
  await expect(context.locator("pre > code")).toHaveText("First context");
  await context.getByRole("button", { name: "Next part" }).click();
  await expect(
    context.getByText("This part has not been received."),
  ).toBeVisible();
  await context.getByRole("button", { name: "Next part" }).click();
  await expect(context.locator("pre > code")).toHaveText("Last context");
  expect(requests).toEqual([
    "/v1/events/execution/result/content/task_output/0",
    "/v1/events/execution/result/content/task_output/1",
    "/v1/events/execution/request/content/model_context/0",
    "/v1/events/execution/request/content/model_context/1",
    "/v1/events/execution/request/content/model_context/2",
  ]);
});

test("restarts observed history after a Journal read failure", async ({
  page,
}) => {
  const item = {
    source_id: "backend",
    version_id: "history-id",
    native_id: "record",
    text: "Retained observation",
    captured_by: "write",
  };
  await page.route("**/v1/memory-versions/history-id", (route) =>
    route.fulfill({ json: item }),
  );
  await page.route("**/v1/memory-versions/history-id/head", (route) =>
    route.fulfill({
      json: { status: "unknown", reason: "no_verified_baseline" },
    }),
  );
  await page.route("**/v1/memory-versions/history-id/uses/page", (route) =>
    route.fulfill({ json: { uses: [], through: "1", next_cursor: null } }),
  );
  let unavailable = true;
  await page.route("**/v1/memory-versions/history-id/history/page", (route) => {
    if (unavailable) {
      return route.fulfill({
        status: 503,
        json: { error: "journal_unavailable" },
      });
    }
    return route.fulfill({
      json: { versions: [item], through: "1", next_cursor: null },
    });
  });

  await openJournal(page, "memories/history-id");
  const history = page.getByRole("region", { name: "Observed history" });
  await expect(history.getByRole("alert")).toHaveText(
    "The Journal could not load this view.",
  );
  unavailable = false;
  await history
    .getByRole("button", { name: "Restart observed history" })
    .click();
  await expect(history.getByText("Currently open version")).toBeVisible();
  await expect(history.getByText(item.text)).toBeVisible();
  await expect(
    history.getByText("End of observed history at this Journal boundary."),
  ).toBeVisible();
});

test("opens extraction attachments and aborts the read when leaving the event", async ({
  page,
}) => {
  let finishRead: () => void = () => undefined;
  const finished = new Promise<void>((resolve) => {
    finishRead = resolve;
  });
  await page.route("**/v1/events/backend/extract?include_runs=true", (route) =>
    route.fulfill({
      json: {
        source_id: "backend",
        position: "14",
        received_at: "2026-12-09T07:00:00Z",
        observation: {
          event_id: "extract",
          session_id: "session",
          payload: {
            kind: "operation",
            name: "extract",
            status: "returned",
            inputs: {
              new_messages: { status: "not_captured" },
              recent_messages: {
                status: "available",
                text: "Already captured",
              },
              existing_memories: { status: "unavailable" },
            },
            output: { status: "not_captured" },
          },
        },
        contents: [
          {
            field: "extraction_new_messages",
            status: "available",
            chunks: 1,
            received: 1,
            byte_length: "15",
          },
          {
            field: "extraction_response",
            status: "available",
            chunks: 1,
            received: 1,
            byte_length: "15",
          },
        ],
        recall_versions: [],
      },
    }),
  );
  await page.route("**/content/extraction_response/0", (route) =>
    route.fulfill({ json: { index: 0, text: "Lookup complete" } }),
  );
  await page.route("**/content/extraction_new_messages/0", async (route) => {
    await finished;
    await route.fulfill({ json: { index: 0, text: "Input captured" } });
  });
  await page.route("**/v1/memories", (route) => route.fulfill({ json: [] }));

  await openJournal(page, "timeline/backend/extract");
  await page.getByText("Read response text").click();
  await expect(page.getByText("Lookup complete")).toBeVisible();
  const requested = page.waitForRequest("**/content/extraction_new_messages/0");
  await page.getByText("Read new messages").click();
  await requested;
  const aborted = page.waitForEvent("requestfailed", (request) =>
    request.url().endsWith("/content/extraction_new_messages/0"),
  );
  try {
    await page.getByRole("link", { name: "Memories", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Memories" })).toBeVisible();
    await aborted;
  } finally {
    finishRead();
  }
  await expect(page.getByText("Input captured")).toHaveCount(0);
});
