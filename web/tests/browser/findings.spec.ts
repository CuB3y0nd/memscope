import { createHash } from "node:crypto";
import { expect, test } from "@playwright/test";
import extractionObservations from "../../../tests/contracts/extraction-observations.json" with { type: "json" };
import runObservations from "../../../tests/contracts/run-observations.json" with { type: "json" };
import {
  eventPage,
  journalEvent,
  type Event,
} from "../../src/journal/evidence/event";
import {
  findingPath,
  type FindingDetail,
} from "../../src/journal/evidence/finding";
import {
  completionDefinition,
  credentials,
  eventFixture,
  execution,
  inspector,
  signIn,
  enableChangeNotice,
  source,
  url,
} from "./workbench";

test("opens a persisted finding and its original independent check", async ({
  page,
}) => {
  test.skip(!process.env["MEMSCOPE_TEST_CHECK"]);
  await page.goto(`${credentials().baseUrl}/findings`);
  await signIn(page);
  const title = "A task result failed an approved check";
  const inbox = page.getByRole("region", { name: "Findings" });
  await expect(inbox.getByRole("link", { name: title })).toHaveCount(1);
  await inbox.getByRole("link", { name: title }).click();
  const finding = new URL(page.url()).searchParams.get("finding");

  const evidence = page.getByRole("region", { name: "Memory Trace" });
  const summary = page.getByRole("region", { name: "Finding summary" });
  await summary.locator('a[href*="kind=check"]').click();
  const detail = inspector(page);
  await expect(detail.getByRole("heading", { name: "Violated" })).toBeVisible();
  await expect(detail.getByText(completionDefinition.statement)).toBeVisible();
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

  await expect(evidence).toBeVisible();
  expect(new URL(page.url()).searchParams.get("finding")).toBe(finding);
  await expect(inbox).toHaveCount(0);
  await page.getByRole("link", { name: "Back to findings" }).click();
  await expect(inbox).toBeVisible();
  await expect(detail).toHaveCount(0);
  await page.goBack();
  await expect(
    detail.getByRole("heading", { name: "Task result recorded" }),
  ).toBeVisible();
});

function writeFinding(write: Event): FindingDetail["finding"] {
  return {
    id: write.observation.event_id,
    revision: "1",
    check_id: "browser-write-check",
    check: { id: "browser-write-approval", revision: "1" },
    check_name: "source_integrity",
    subject_kind: "mutation",
    investigation: {
      stage: "stopped",
      reasons: ["normal_task_use_unverified"],
    },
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
  let showSecondaryConcern = false;
  const explanation = {
    reason: `${headline} ${rationale}`,
    write_excerpt: "east locker",
    source_excerpts: [{ slot: 4, text: "moved my notebook" }],
  };
  const finding = writeFinding(journalEvent.parse(await recorded.json()));
  const selection = findingPath(finding);
  const sibling = {
    ...finding,
    id: "browser-evolution-finding",
    check_id: "browser-evolution-check",
    check: { id: "browser-evolution-approval", revision: "1" },
    check_name: "Memory State Evolution",
    investigation: null,
    summary: "The update dropped the earlier restriction.\nThe notice kept it.",
  };
  const otherSource = {
    ...sibling,
    id: "browser-other-source-finding",
    subject: { ...finding.subject, source_id: "unrelated-source" },
    summary: "A write at another source contradicted its notice.",
  };
  const sameWrite = [{ ...finding, summary: explanation.reason }, sibling];

  // Fixture only the Finding projection. The signed-in Workbench reads the
  // immutable write and extraction from the disposable Journal.
  await page.route("**/v1/findings/inbox", (route) =>
    route.fulfill({
      json: {
        items: [...sameWrite, otherSource].map((entry) => ({
          kind: "violation",
          entry,
        })),
        next: null,
      },
    }),
  );
  await page.route(
    `**/v1/findings?source_id=${source}&event_id=${write.event_id}`,
    (route) =>
      route.fulfill({
        json: {
          findings: sameWrite,
          truncated: false,
        },
      }),
  );
  let activeFinding = finding;
  await page.route(`**/v1/findings/${selection}`, (route) =>
    route.fulfill({
      json: {
        finding: activeFinding,
        current: true,
        explanation: showSecondaryConcern
          ? {
              ...explanation,
              concerns: [
                {
                  headline: "Notebook placement is unconfirmed",
                  reason:
                    "The move alone does not establish where it was left.",
                  source_excerpt: { slot: 4, text: "I moved my notebook" },
                  write_excerpt: "The notebook is in",
                  evidence_needed: "A message confirming where it was left.",
                },
              ],
            }
          : explanation,
        repair_attempts: [
          {
            experiment: "439ee446-00df-41d6-aab6-bab8542a206e",
            candidate: 1,
            execution: 1,
            verified: false,
            revisable: false,
            stops: ["normal_task_use_unverified"],
            evidence: null,
          },
        ],
      },
    }),
  );
  const comparisonPath = `**/v1/findings/${selection}/evidence`;
  let comparisonReads = 0;
  page.on("request", (request) => {
    if (
      new URL(request.url()).pathname === `/v1/findings/${selection}/evidence`
    )
      comparisonReads += 1;
  });
  const input =
    extractionObservations.events[0]?.payload.inputs?.new_messages.text;
  if (!input) throw new Error("No captured conversation in the fixture");
  const comparison = {
    extraction: { source_id: source, event_id: original.event_id },
    source: {
      before: "I ",
      highlight: "moved my notebook",
      after: " this morning.",
      earlier: false,
      later: false,
    },
    memory: {
      before: "The notebook is in the ",
      highlight: "east locker",
      after: ".",
      earlier: false,
      later: false,
    },
    conversation: {
      field: "extraction_new_messages",
      sha256: createHash("sha256").update(input).digest("hex"),
      byte_length: Buffer.byteLength(input),
      start: input.indexOf("moved my notebook"),
      text: "moved my notebook",
    },
  };
  await page.route(comparisonPath, (route) =>
    route.fulfill({ json: comparison }),
  );
  const proposed = {
    hypothesis: "The extraction may have supplied a location.",
    affected_task: "Where should I go?",
    normal_task: "What time does the desk open?",
    prediction: "Only one should mention the locker.",
    replacement: "The user moved their notebook.",
    through: finding.through,
    citations: [
      {
        origin: {
          kind: "recording",
          field: "stored_memory",
          event: finding.subject,
          slot: null,
          received_at: "2026-04-15T10:00:00.123456Z",
        },
        start: 0,
        end: 15,
      },
      {
        origin: {
          kind: "recording",
          field: "extraction_date",
          event: comparison.extraction,
          slot: 5,
          received_at: "2026-04-15T10:00:00.123456Z",
        },
        start: 0,
        end: 10,
      },
    ],
  };
  const proposalPath = "**/v1/findings/" + selection + "/proposal";
  await page.route(proposalPath, (route) => route.fulfill({ json: proposed }));
  const memoryUsePath = `**/v1/findings/${selection}/memory-use`;
  await page.route(memoryUsePath, (route) =>
    route.fulfill({ contentType: "application/json", body: "null" }),
  );
  await enableChangeNotice(page);
  await page.goto(`${baseUrl}/findings`);
  await signIn(page);
  const inbox = page.getByRole("region", { name: "Findings" });
  const listed = inbox.getByRole("link", { name: headline, exact: true });
  const search = inbox.getByRole("searchbox", { name: "Search findings" });
  await expect(listed).toBeVisible();
  await expect(inbox.getByText("2 Findings on the Same Write")).toHaveCount(1);
  await expect(inbox.getByText("Normal task needs evidence")).toBeVisible();
  await expect(inbox.getByText(rationale)).toHaveCount(0);
  await search.fill("nothing matches");
  await expect(listed).toHaveCount(0);
  await search.fill("LOCKER");
  await listed.click();
  const title = page.getByRole("heading", { level: 1, name: headline });
  await expect(title).toBeVisible();
  const summary = page.getByRole("region", { name: "Finding summary" });
  const sameWriteChecks = page.getByRole("region", {
    name: "Other Findings on This Write",
  });
  await expect(sameWriteChecks.getByRole("link")).toHaveCount(1);
  await expect(sameWriteChecks.getByRole("link")).toHaveAttribute(
    "href",
    /browser-evolution-finding/,
  );
  const evidence = page.getByRole("region", { name: "Memory Trace" });
  await expect(summary.getByText(rationale)).toBeVisible();
  const backtrace = page.getByRole("region", { name: "Repair Backtrace" });
  await expect(
    backtrace.getByRole("heading", { name: "Normal task needs evidence" }),
  ).toBeVisible();
  await expect(backtrace).toContainText(
    "The normal task did not show comparable use of the edited memory in both copies",
  );
  await expect(
    page.getByRole("button", { name: "Apply", exact: true }),
  ).toHaveCount(0);
  await expect(backtrace).toContainText("What time does the desk open?");
  await expect(
    backtrace.getByRole("tablist", { name: "Repair runs" }),
  ).toHaveCount(0);
  const proposal = page.getByRole("region", { name: "Proposed Repair" });
  await expect(proposal).toContainText(proposed.replacement);
  activeFinding = {
    ...finding,
    investigation: {
      stage: "stopped",
      reasons: ["no_proposal", "missing_control"],
    },
  };
  await page.evaluate(() => window.dispatchEvent(new Event("journal-commit")));
  await expect(backtrace.getByRole("listitem")).toHaveText([
    "The Analyst could not ground a separate normal task to check for regressions.",
  ]);
  await expect(proposal).toHaveCount(0);
  await expect(backtrace.getByRole("definition")).toHaveCount(0);
  const analyst = backtrace.getByRole("tab", {
    name: "Analyst Investigation Blocked",
  });
  await expect(analyst).toHaveAttribute("aria-selected", "true");
  await analyst.focus();
  await analyst.press("ArrowDown");
  await expect(
    backtrace.getByRole("link", { name: "Open Checked Observation" }),
  ).toHaveAttribute("href", new RegExp(write.event_id));
  activeFinding = {
    ...finding,
    investigation: {
      stage: "stopped",
      reasons: ["missing_control", "no_proposal"],
    },
  };
  await page.evaluate(() => window.dispatchEvent(new Event("journal-commit")));
  await expect(
    backtrace.getByRole("tab", { name: "Task Review Blocked" }),
  ).toHaveAttribute("aria-selected", "true");
  await expect(
    backtrace.getByRole("heading", {
      name: "Normal task needs separate evidence",
    }),
  ).toBeVisible();
  await expect(backtrace).toContainText(
    "The normal task needs a separate fact that the source and stored memory both support.",
  );
  await expect(backtrace).toContainText(
    "No revised proposal was recorded, so the comparison did not run.",
  );
  await expect(backtrace.getByRole("term")).toHaveText([
    "Affected Task in Earlier Proposal",
    "Normal Task in Earlier Proposal",
  ]);
  await expect(backtrace.getByRole("definition")).toHaveText([
    proposed.affected_task,
    proposed.normal_task,
  ]);
  await expect(proposal).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Apply", exact: true }),
  ).toHaveCount(0);
  activeFinding = {
    ...finding,
    investigation: {
      stage: "stopped",
      reasons: [
        "treatment_affected_answer_undetermined",
        "treatment_normal_answer_undetermined",
      ],
    },
  };
  await page.evaluate(() => window.dispatchEvent(new Event("journal-commit")));
  await expect(backtrace.getByRole("listitem")).toHaveText([
    "The affected task’s answer could not be verified on the edited copy.",
  ]);
  await expect(backtrace).toContainText(proposed.affected_task);
  await backtrace.getByRole("tab", { name: "Normal Task Blocked" }).click();
  await expect(backtrace.getByRole("listitem")).toHaveText([
    "The normal task’s answer could not be verified on the edited copy.",
  ]);
  await expect(backtrace).toContainText(proposed.normal_task);
  activeFinding = {
    ...finding,
    investigation: { stage: "stopped", reasons: ["state_review_out_of_scope"] },
  };
  await page.evaluate(() => window.dispatchEvent(new Event("journal-commit")));
  await expect(backtrace).toContainText(
    "The review did not cite evidence for a required fact or for a conflicting claim in the memory.",
  );
  activeFinding = {
    ...finding,
    investigation: {
      stage: "stopped",
      reasons: [
        "control_state_review_out_of_scope",
        "treatment_state_review_out_of_scope",
      ],
    },
  };
  await page.evaluate(() => window.dispatchEvent(new Event("journal-commit")));
  await expect(backtrace.getByRole("listitem")).toHaveText([
    "The state review of the original copy did not cite evidence within its approved scope.",
    "The state review of the edited copy did not cite evidence within its approved scope.",
  ]);
  await expect(
    page.getByRole("button", { name: "Apply", exact: true }),
  ).toHaveCount(0);
  activeFinding = {
    ...finding,
    investigation: {
      stage: "stopped",
      reasons: ["leading_question", "unsupported_task", "missing_control"],
    },
  };
  await page.evaluate(() => window.dispatchEvent(new Event("journal-commit")));
  await expect(
    backtrace.getByRole("tab", { name: "Task Review Blocked" }),
  ).toHaveAttribute("aria-selected", "true");
  await expect(backtrace.getByRole("definition")).toHaveText([
    proposed.affected_task,
    proposed.normal_task,
  ]);
  await expect(proposal).toContainText(proposed.replacement);
  await expect(
    proposal.getByLabel("Memory text comparison").locator("del"),
  ).toBeVisible();
  await expect(
    proposal.getByLabel("Memory text comparison").locator("ins"),
  ).toBeVisible();
  await expect(
    page.getByText(proposed.hypothesis, { exact: true }),
  ).toHaveCount(0);
  await expect(
    proposal.getByRole("link", { name: "Stored memory" }),
  ).toBeVisible();
  await expect(
    proposal.getByRole("link", { name: "Extraction reference date" }),
  ).toHaveAttribute("href", new RegExp(original.event_id));
  await expect(
    summary
      .getByRole("region", { name: "Why This Was Flagged" })
      .getByText(headline),
  ).toHaveCount(0);
  const excerpts = summary.getByRole("region", {
    name: "Evidence",
    exact: true,
  });
  await expect(excerpts.locator("figcaption")).toHaveText([
    "Flagged Memory",
    "Supporting Evidence",
  ]);
  await expect(excerpts.locator("mark")).toHaveText([
    "east locker",
    "moved my notebook",
  ]);
  await expect(
    excerpts
      .getByRole("group", { name: "Source Message", exact: true })
      .locator("blockquote"),
  ).toHaveText("I moved my notebook this morning.");
  await expect(
    excerpts.locator("figure").first().locator("blockquote"),
  ).toHaveText("The notebook is in the east locker.");
  await evidence.getByRole("link", { name: "View Conversation" }).click();
  const conversation = inspector(page).getByRole("region", {
    name: "Conversation input",
  });
  const turns = conversation.getByRole("listitem");
  await expect(turns).toHaveCount(3);
  await expect(turns.nth(1).locator("mark")).toHaveText("moved my notebook");
  await expect(turns.first()).toContainText("Think about the last time");
  await expect(turns.last()).toContainText("Do you remember where you put it?");
  await expect(turns.first()).not.toContainText("Was the front desk open?");
  await turns.first().getByRole("button", { name: "Expand message" }).click();
  await expect(turns.first()).toContainText("Was the front desk open?");
  await turns.first().getByRole("button", { name: "Show less" }).click();
  await expect(turns.first()).not.toContainText("Was the front desk open?");
  await conversation
    .getByRole("button", { name: "Show earlier messages" })
    .click();
  await expect(turns).toHaveCount(4);
  await conversation
    .getByRole("button", { name: "Show later messages" })
    .click();
  await expect(turns).toHaveCount(5);
  await page.reload();
  await expect(turns.nth(1).locator("mark")).toHaveText("moved my notebook");
  const laterCitation = new URL(page.url());
  laterCitation.searchParams.set(
    "through",
    String(BigInt(finding.through) + 1n),
  );
  await page.goto(laterCitation.href);
  await expect(turns.nth(1).locator("mark")).toHaveText("moved my notebook");
  await page.route(comparisonPath, (route) =>
    route.fulfill({
      json: {
        ...comparison,
        conversation: { ...comparison.conversation, sha256: "0".repeat(64) },
      },
    }),
  );
  await page.reload();
  await expect(conversation).toContainText(
    "The checked wording cannot be located in the recorded conversation.",
  );
  await expect(conversation.locator("mark")).toHaveCount(0);
  await page.unroute(comparisonPath);
  await page.route(comparisonPath, (route) =>
    route.fulfill({ json: comparison }),
  );
  await page.reload();
  const memoryUse = evidence.getByRole("region", {
    name: "Use in a model request",
  });
  await expect(
    evidence.getByRole("link", { name: "Lineage Graph", exact: true }),
  ).toHaveAttribute("href", /kind=memory/);
  await expect(
    evidence.locator('.lineage-wires > path[data-relation="extraction"]'),
  ).toHaveCount(1);
  const useEdge = evidence.locator(
    '.lineage-wires > path[data-relation="use"]',
  );
  await expect(useEdge).toHaveCount(0);
  await expect(
    memoryUse.getByText(
      "No verified model request included the flagged version.",
    ),
  ).toBeVisible();
  const context = eventFixture.parse(runObservations.events[0]);
  const recordedContext = await request.get(
    `${baseUrl}/v1/events/${execution}/${context.event_id}`,
    { headers },
  );
  expect(recordedContext.ok()).toBe(true);
  const { position } = journalEvent.parse(await recordedContext.json());
  await page.unroute(proposalPath);
  await page.route(proposalPath, (route) =>
    route.fulfill({ contentType: "application/json", body: "null" }),
  );
  await page.unroute(memoryUsePath);
  await page.route(memoryUsePath, (route) =>
    route.fulfill({
      json: {
        context: { source_id: execution, event_id: context.event_id },
        through: position,
      },
    }),
  );
  await page.evaluate(() => window.dispatchEvent(new Event("journal-commit")));
  await expect(
    memoryUse.getByText("This memory version was sent to a model."),
  ).toBeVisible();
  await expect(useEdge).toHaveCount(1);
  await expect(proposal).toHaveCount(0);
  await memoryUse.getByRole("link", { name: "Open model request" }).click();
  expect(new URL(page.url()).searchParams.get("through")).toBe(position);
  const detail = inspector(page);
  await expect(
    detail.getByRole("heading", { name: /Model context recorded/ }),
  ).toBeVisible();
  await expect(title).toBeVisible();
  await expect(evidence.getByText(rationale)).toHaveCount(0);
  await expect(evidence.locator("mark")).toHaveCount(0);
  await expect(evidence).not.toContainText(
    "The notebook is in the east locker.",
  );
  await evidence.getByRole("link", { name: "Open recorded write" }).click();
  const writeEvidence = detail.getByRole("region", {
    name: "Memory write evidence",
  });
  const related = writeEvidence.getByRole("navigation", {
    name: "Related findings",
  });
  await expect(related.getByRole("link", { name: headline })).toBeVisible();
  await expect(writeEvidence.locator("mark")).toHaveCount(0);
  await expect(
    writeEvidence.getByText("The notebook is in the east locker.", {
      exact: true,
    }),
  ).toHaveCount(1);
  await evidence.getByRole("link", { name: "View Conversation" }).click();
  const selected = new URL(page.url()).searchParams;
  expect(selected.get("id")).toBe(original.event_id);
  expect(selected.get("source")).toBe(source);
  expect(selected.get("through")).toBe(finding.through);
  expect(selected.get("finding")).toBe(selection);
  await expect(
    detail.getByRole("heading", { name: "Conversation input" }),
  ).toBeVisible();
  await expect(
    detail.getByRole("heading", {
      name: "Memories Written by This Extraction",
    }),
  ).toHaveCount(0);
  await expect(
    detail.getByText("I moved my notebook this morning.", {
      exact: true,
    }),
  ).toBeVisible();
  await page.reload();
  await expect(
    detail.getByRole("tab", { name: "Model Response" }),
  ).toBeVisible();

  const beforeWrite = comparisonReads;
  await page.goto(url("event", write.event_id, source));
  await expect(writeEvidence).toContainText(
    "The notebook is in the east locker.",
  );
  const linkedFinding = related.getByRole("link", { name: headline });
  await expect(linkedFinding).toBeVisible();
  await expect(writeEvidence.getByText("Original input excerpt")).toHaveCount(
    0,
  );
  await expect(writeEvidence.locator("mark")).toHaveCount(0);
  expect(comparisonReads).toBe(beforeWrite);
  await linkedFinding.click();
  await expect(title).toBeVisible();
  await expect(detail).toHaveCount(0);
  await expect(excerpts.locator("mark")).toHaveText([
    "east locker",
    "moved my notebook",
  ]);

  await page.route(comparisonPath, (route) =>
    route.fulfill({
      json: {
        ...comparison,
        memory: {
          ...comparison.memory,
          before: "",
          highlight: "The notebook is in the east locker.",
          after: "",
        },
      },
    }),
  );
  await page.reload();
  await expect(excerpts.locator("mark.evidence-passage")).toHaveText(
    "The notebook is in the east locker.",
  );
  await expect(excerpts.locator("mark:not(.evidence-passage)")).toHaveText(
    "moved my notebook",
  );

  // A truncated inbox must still show the published finding on the exact write.
  await page.route("**/v1/findings", (route) =>
    route.fulfill({ json: { findings: [], truncated: true } }),
  );
  const activityParams = new URLSearchParams({
    trace: "memory",
    observation: write.event_id,
    observationSource: source,
  });
  await page.goto(`${baseUrl}/traces?${activityParams.toString()}`);
  const pinned = page
    .getByRole("region", { name: "Recorded activity" })
    .getByRole("listitem")
    .and(page.locator("[aria-current=true]"));
  const badge = pinned.getByRole("link", { name: `Finding ${headline}` });
  await expect(badge).toBeVisible();
  await badge.click();
  await expect(title).toBeVisible();
  expect(new URL(page.url()).searchParams.get("finding")).toBe(selection);
  showSecondaryConcern = true;
  await page.evaluate(() => window.dispatchEvent(new Event("journal-commit")));
  const issues = summary.getByRole("region", { name: "Why This Was Flagged" });
  await expect(issues.getByRole("heading", { level: 3 })).toHaveText([
    headline,
    "Notebook placement is unconfirmed",
  ]);
  await expect(issues.locator("figcaption")).toHaveText([
    "Flagged Memory",
    "Supporting Evidence",
    "Flagged Memory",
    "Supporting Evidence",
  ]);
  await expect(issues.getByText("Confirmed", { exact: true })).toHaveCount(0);
  await expect(
    issues.getByText("Needs Evidence", { exact: true }),
  ).toBeVisible();
  await expect(issues).toContainText("A message confirming where it was left.");
  await expect(
    page.getByRole("button", { name: "Apply", exact: true }),
  ).toHaveCount(0);

  const reportedAnswer = {
    result: { source_id: execution, event_id: context.event_id },
    input: "Where is my notebook?",
    recorded_at: "2026-04-15T10:00:00Z",
  };
  const handoff = {
    finding: { id: finding.id, revision: finding.revision },
    question: "Explain the misplaced notebook.",
    through: finding.through,
    prepared: false,
    focused_task: null,
    available_tasks: [reportedAnswer],
    initial_evidence: [],
  };
  await page.route(`**/v1/findings/${selection}/investigation`, (route) => {
    if (route.request().method() === "POST") {
      expect(route.request().postDataJSON()).toEqual({
        task_result: reportedAnswer.result,
      });
      return route.fulfill({
        json: {
          ...handoff,
          prepared: true,
          focused_task: reportedAnswer,
          available_tasks: [],
        },
      });
    }
    return route.fulfill({ json: handoff });
  });
  activeFinding = { ...finding, investigation: null };
  await page.reload();
  await summary
    .getByRole("button", { name: "Investigate", exact: true })
    .click();
  const investigation = page.getByRole("dialog", {
    name: "Investigate Finding",
  });
  await expect(investigation).toBeVisible();
  await investigation
    .getByRole("combobox", { name: "Investigate a recorded answer" })
    .click();
  await page.getByRole("option", { name: /where is my notebook/i }).click();
  await investigation
    .getByRole("button", { name: "Use This Evidence" })
    .click();
  await expect(
    investigation.getByText("Selected answer", { exact: true }),
  ).toBeVisible();
  await investigation
    .getByRole("button", { name: "Close investigation" })
    .click();
  await expect(investigation).toHaveCount(0);
  await expect(
    summary.getByRole("button", { name: "Investigate", exact: true }),
  ).toHaveCount(0);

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
      json: {
        finding: historical,
        current: false,
        explanation: null,
        repair_attempts: [],
      },
    }),
  );
  const params = new URLSearchParams({
    finding: historicalSelection,
  });
  await page.goto(`${baseUrl}/workbench?${params.toString()}`);
  await expect(
    evidence.getByText("This extraction arrived after the original check."),
  ).toBeVisible();
  await expect(
    evidence.getByRole("link", { name: "View Conversation" }),
  ).toHaveCount(0);
  await evidence.getByRole("link", { name: "Open recorded write" }).click();
  await expect(
    detail.getByRole("heading", { name: "Memory write" }),
  ).toBeVisible();
  await expect(
    detail.getByRole("link", { name: "View conversation" }),
  ).toHaveCount(0);
  await expect(related.getByRole("link")).toHaveCount(1);
  await expect(writeEvidence.locator("mark")).toHaveCount(0);
});
