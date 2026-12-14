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
  const manager = process.env["MEMSCOPE_TEST_RULE_MANAGER"];
  if (!manager)
    throw new Error("The Journal runner must provide the rules manager");
  const { baseUrl } = credentials();
  await page.goto(`${baseUrl}/rules`);
  await signIn(page, manager);
  await page.getByRole("link", { name: "New rule" }).click();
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
    `${baseUrl}/v1/specifications/${first.id}/${first.revision}`,
  );
  expect(historical.ok()).toBe(true);

  await page.getByRole("link", { name: "Edit rule" }).click();
  await page.getByText("Stop this rule", { exact: true }).click();
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Revoke binding" }).click();
  await expect(
    page.getByText("No approved rules are available."),
  ).toBeVisible();
  await page.getByRole("link", { name: "New rule" }).click();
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

test("limits rule editing to the independent rule manager", async ({
  page,
}) => {
  test.skip(!process.env["MEMSCOPE_TEST_RULE_EDITOR"]);
  const reviewer = process.env["MEMSCOPE_TEST_APPROVER"];
  if (!reviewer)
    throw new Error("The Journal runner must provide the reference approver");
  await page.goto(`${credentials().baseUrl}/rules`);
  await signIn(page, reviewer);
  await expect(
    page.getByRole("heading", { name: "Rules", exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: "New rule" })).toHaveCount(0);
  await page.goto(`${credentials().baseUrl}/rules/edit`);
  await expect(
    page.getByText("Rule editing requires a rule manager account."),
  ).toBeVisible();
  await expect(
    page.getByRole("textbox", { name: "MemSpec source" }),
  ).toHaveCount(0);
});
