import { expect, test } from "@playwright/test";
import { ruleReference } from "../../src/journal/evidence/check";
import { credentials, signIn } from "./workbench";

const source = `rule browser_completion {
    on TaskResult as event;
    require event.payload.outcome == TaskOutcome.Completed;
}
`;

test("manages a public rule through draft, approval, mode replacement and revocation", async ({
  page,
}) => {
  test.skip(!process.env["MEMSCOPE_TEST_RULE_EDITOR"]);
  const { baseUrl } = credentials();
  await page.goto(`${baseUrl}/rules`);
  await signIn(page);
  await page.goto(`${baseUrl}/rules/edit`);
  await expect(page.locator(".cm-editor")).toBeVisible();
  const csrfDenied = await page.request.post(
    `${baseUrl}/v1/specifications/check`,
    {
      headers: { Origin: baseUrl },
      data: { version: 1, source },
    },
  );
  expect(csrfDenied.status()).toBe(403);

  await page.getByLabel("Specification name").fill("Completion in a browser");
  await page.getByLabel("Import .mspec").setInputFiles({
    name: "completion.mspec",
    mimeType: "text/plain",
    buffer: Buffer.from('criterion comment_text = "😀";\r\n?'),
  });
  await page.getByRole("button", { name: "Check source" }).click();
  await expect(page.getByRole("alert")).toContainText("Line 2, column 1");
  await expect(
    page.getByRole("button", { name: "Review binding" }),
  ).toBeDisabled();
  await page.getByRole("button", { name: "Save source draft" }).click();
  await expect(page.getByRole("heading", { name: "Edit draft" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("alert")).toContainText("Line 2, column 1");

  await page.getByRole("button", { name: "Use plain text" }).click();
  await page.getByRole("textbox", { name: "MemSpec source" }).fill(source);
  await page.getByRole("button", { name: "Check source" }).click();
  await page
    .getByLabel("Approval basis")
    .fill("Require completion for this disposable Journal.");
  await expect(page.getByRole("radio", { name: /^Selected/ })).toBeChecked();
  await page.getByRole("button", { name: "Review binding" }).click();
  const review = page.getByRole("region", { name: "Review approval" });
  await expect(review).toContainText("Agent execution");
  const activation = page.waitForResponse((r) =>
    r.url().endsWith("/v1/specifications/approve"),
  );
  await review.getByRole("button", { name: "Approve rule" }).click();
  const first = ruleReference.parse(await (await activation).json());
  await expect(page.getByRole("region", { name: "Binding" })).toContainText(
    "Selected",
  );

  await page.getByRole("link", { name: "Edit rule" }).click();
  await page.getByRole("radio", { name: /^Continuous/ }).check();
  await page.getByRole("button", { name: "Review binding" }).click();
  await expect(review).toContainText("Selected → Continuous");
  await page.setViewportSize({ width: 390, height: 800 });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(391);

  const replacement = page.waitForResponse((r) =>
    r.url().endsWith("/v1/specifications/approve"),
  );
  await review.getByRole("button", { name: "Approve rule" }).click();
  const second = ruleReference.parse(await (await replacement).json());
  expect(second.revision).toBe("2");
  await expect(page.getByRole("region", { name: "Binding" })).toContainText(
    "Continuous",
  );
  const historical = await page.request.get(
    `${baseUrl}/v1/checks/approvals/${first.id}/${first.revision}`,
  );
  expect(historical.ok()).toBe(true);

  await page.getByRole("link", { name: "Edit rule" }).click();
  await page.getByText("Stop this rule", { exact: true }).click();
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Revoke binding" }).click();
  await expect(
    page.getByText("No approved rules are available."),
  ).toBeVisible();
  await page.goto(`${baseUrl}/rules/edit`);
  await page.getByRole("button", { name: "Save source draft" }).click();
  await expect(page.getByRole("heading", { name: "Edit draft" })).toBeVisible();
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Discard draft" }).click();
  await expect(
    page.getByRole("heading", { name: "Rules", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Untitled specification" }),
  ).toHaveCount(0);
});

test("opens the rule editor after signing in to the Workbench", async ({
  page,
}) => {
  test.skip(!process.env["MEMSCOPE_TEST_RULE_EDITOR"]);
  const { baseUrl } = credentials();
  await page.goto(`${baseUrl}/rules/edit`);
  await expect(page.getByLabel("Workbench access token")).toBeVisible();
  await expect(page.locator(".cm-editor")).toHaveCount(0);
  const denied = await page.request.get(
    `${baseUrl}/v1/specifications/management`,
  );
  expect(denied.status()).toBe(401);

  await signIn(page);
  await expect(page.getByRole("heading", { name: "New rule" })).toBeVisible();
  await expect(page.locator(".cm-editor")).toBeVisible();
});

test("authors a registered check with an explicit question and trigger", async ({
  page,
}) => {
  test.skip(!process.env["MEMSCOPE_TEST_RULE_EDITOR"]);
  const { baseUrl } = credentials();
  await page.goto(`${baseUrl}/rules`);
  await signIn(page);
  await page.getByRole("button", { name: "New check", exact: true }).click();
  const question =
    "Does the memory keep the original speaker and any uncertainty?";
  await page.getByLabel("Start from a preset").selectOption("Memory integrity");
  await page.getByLabel("Check name").fill("Speaker and uncertainty");
  await page.getByLabel("What should this check?").fill(question);
  await page.getByRole("radio", { name: /When a memory is written/ }).check();
  await page.getByRole("button", { name: "Save check" }).click();

  const detail = page.getByRole("article", { name: "Speaker and uncertainty" });
  await expect(detail.getByText(question, { exact: true })).toBeVisible();
  await expect(
    detail.getByText("When a memory is written", { exact: true }),
  ).toBeVisible();
  await detail.getByRole("button", { name: "Edit check" }).click();
  await expect(page.getByLabel("What should this check?")).toHaveValue(
    question,
  );
  await page.getByRole("radio", { name: "When I select a recording" }).check();
  await page.getByRole("button", { name: "Save check" }).click();
  await expect(
    detail.getByText("When I select a recording", { exact: true }),
  ).toBeVisible();
  await detail.getByRole("button", { name: "Edit check" }).click();
  await page.getByRole("button", { name: "Disable check" }).click();
  await expect(
    page.getByRole("link", { name: /Speaker and uncertainty/ }),
  ).toHaveCount(0);
});
