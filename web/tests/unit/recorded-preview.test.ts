import { expect, test, vi } from "vitest";
import hosting from "../../../benchmarks/scenarios/memory-integrity/aspen-unverified-hosting.json" with { type: "json" };
import { journal } from "../../demo/journal.ts";
import { createPlayback } from "../../demo/playback.ts";
import { readRecording, replayCases } from "../../demo/scenarios.ts";
import {
  checkPreparation,
  pendingChecks,
} from "../../src/journal/evidence/check.ts";
import { contentPart } from "../../src/journal/evidence/content.ts";
import { journalEvent } from "../../src/journal/evidence/event.ts";
import {
  findingDetail,
  findingEvidence,
  findingInbox,
  findingPage,
} from "../../src/journal/evidence/finding.ts";
import {
  memoryHead,
  memoryUses,
  versionLineage,
} from "../../src/journal/evidence/memory.ts";
import { runEvidence } from "../../src/journal/evidence/run.ts";
import aspenTaskReviewRecording from "../fixtures/recorded-preview/aspen-task-review.json" with { type: "json" };
import aspenRecording from "../fixtures/recorded-preview/aspen.json" with { type: "json" };

const aspenTaskReview = readRecording(
  hosting,
  "integrity",
  aspenTaskReviewRecording,
);
const historicalAspen = readRecording(
  { ...hosting, title: `${hosting.title} (historical control)` },
  "integrity",
  aspenRecording,
);
const recordings = [
  ...Object.values(replayCases),
  aspenTaskReview,
  historicalAspen,
];

function receiptMs(received: string) {
  return Date.parse(received.replace(" ", "T") + "Z");
}

test("changing playback speed continues from the same recorded position", () => {
  const now = vi.spyOn(performance, "now").mockReturnValue(1000);
  try {
    const run = createPlayback(replayCases.cedar);
    now.mockReturnValue(2000);
    expect(run.elapsed()).toBe(1000);
    run.setRate(2.5);
    expect(run.elapsed()).toBe(1000);

    now.mockReturnValue(2400);
    expect(run.elapsed()).toBe(2000);
    run.setRate(3);
    expect(run.elapsed()).toBe(2000);
    now.mockReturnValue(2800);
    expect(run.elapsed()).toBe(3200);
    run.setRate(3.5);
    expect(run.elapsed()).toBe(3200);
    now.mockReturnValue(3200);
    expect(run.elapsed()).toBe(4600);
    run.setRate(1.5);
    now.mockReturnValue(3600);
    expect(run.elapsed()).toBe(5200);
    run.setRate(1);
    now.mockReturnValue(3800);
    expect(run.elapsed()).toBe(5400);
  } finally {
    now.mockRestore();
  }
});

test.each(recordings)(
  "$title keeps the original reply and check intervals at 1×",
  (scenario) => {
    const run = createPlayback(scenario);
    const start = scenario.events[0];
    const first = scenario.turns[0];
    const checked = scenario.checks[0];
    if (!start || !first || !checked) throw new Error("Expected a recording");
    const index = new Map(
      scenario.events.map((event) => [
        event.position,
        receiptMs(event.received_at),
      ]),
    );
    expect(run.status(0).rate).toBe(1);
    for (const event of scenario.events) {
      expect(run.due(event.position)).toBe(
        receiptMs(event.received_at) - receiptMs(start.received_at),
      );
    }
    const input = index.get(first.input);
    const result = index.get(first.result);
    if (input === undefined || result === undefined)
      throw new Error("Expected the first reply's receipts");
    expect(run.due(first.result) - run.due(first.input)).toBe(result - input);
    expect(run.status(run.due(first.result) - 1).turns).toEqual([
      { role: "user", text: first.prompt },
    ]);
    expect(run.status(run.due(first.result)).turns[1]).toEqual({
      role: "assistant",
      html: first.html,
    });
    expect(run.due(checked.check_id)).toBe(
      Date.parse(checked.checked_at) - receiptMs(start.received_at),
    );
  },
);

test.each(recordings)(
  "$title reopens recorded checks at their original evidence boundary",
  (scenario) => {
    const now = vi.spyOn(performance, "now").mockReturnValue(0);
    try {
      const run = createPlayback(scenario);
      const queue = new URL("http://127.0.0.1/v1/checks/pending");
      const prepare = new URL("http://127.0.0.1/v1/checks/prepare");
      for (const recorded of scenario.checks) {
        const job = scenario.check_jobs?.[recorded.check_id];
        const selection = {
          check: recorded.check,
          subject: recorded.subject,
          ...(job ? { job_id: job } : {}),
        };
        now.mockReturnValue(run.due(recorded.check_id) - 1);
        expect(pendingChecks.parse(journal(queue, run)).items).toContainEqual(
          expect.objectContaining({ ...selection, check_id: null }),
        );
        const pending = checkPreparation.parse(
          journal(prepare, run, selection),
        );
        expect(pending).toMatchObject({
          can_run: false,
          registration: { status: "pending", check_id: null },
          preview: { through: recorded.through, gaps: [] },
        });
        expect(pending.preview.evidence.map(({ role }) => role)).toContain(
          scenario.category === "integrity" ? "New Messages" : "Change notice",
        );
        expect(
          journal(prepare, run, {
            ...selection,
            subject: { ...selection.subject, source_id: "another-source" },
          }),
        ).toBeUndefined();

        now.mockReturnValue(run.due(recorded.check_id));
        const completed = checkPreparation.parse(
          journal(prepare, run, selection),
        );
        expect(completed.registration).toMatchObject({
          status: "evaluated",
          check_id: recorded.check_id,
        });
        const remaining = pendingChecks.parse(journal(queue, run)).items;
        expect(
          remaining.some(({ check_id }) => check_id === recorded.check_id),
        ).toBe(recorded.outcome === "inconclusive");
      }
    } finally {
      now.mockRestore();
    }
  },
);

test("Cedar lists each transcript task while retaining its administrative notices as evidence", () => {
  const now = vi.spyOn(performance, "now").mockReturnValue(0);
  try {
    const scenario = replayCases.cedar;
    const run = createPlayback(scenario);
    const last = scenario.turns.at(-1);
    if (!last) throw new Error("Expected a recorded conversation");
    now.mockReturnValue(run.due(last.result));
    const tasks = scenario.turns.map(({ input }) => {
      const event = scenario.events.find(({ position }) => position === input);
      if (!event || event.observation.payload.kind !== "task_started")
        throw new Error("Missing the recorded task for this turn");
      return { source_id: event.source_id, run_id: event.observation.run_id };
    });
    const list = journal(new URL("http://127.0.0.1/v1/tasks"), run);
    expect(list).toMatchObject({ tasks: tasks.reverse() });

    const notice = scenario.events[0];
    if (!notice) throw new Error("Missing a recorded notice");
    expect(
      tasks.some(({ run_id }) => run_id === notice.observation.run_id),
    ).toBe(false);
    const url = new URL(
      `http://127.0.0.1/v1/events/${notice.source_id}/${notice.observation.event_id}`,
    );
    expect(journal(url, run)).toEqual(notice);
  } finally {
    now.mockRestore();
  }
});

test("uses the recorded change notice even when it belongs to another run", () => {
  const scenario = replayCases.cedar;
  const finding = scenario.findings[0];
  const write = scenario.events.find(
    ({ observation }) =>
      observation.event_id === finding?.entry.subject.event_id,
  );
  if (!finding || !write) throw new Error("Expected a recorded Finding");
  const notice = scenario.events.find(
    ({ observation }) =>
      observation.payload.kind === "task_started" &&
      observation.run_id !== write.observation.run_id,
  );
  if (!notice) throw new Error("Expected a separate recorded notice");
  const transition = {
    notice: {
      source_id: notice.source_id,
      event_id: notice.observation.event_id,
    },
    prior_version_id: null,
  };
  const now = vi.spyOn(performance, "now").mockReturnValue(0);
  try {
    const run = createPlayback({
      ...scenario,
      findings: [{ ...finding, transition }],
    });
    const { entry } = finding;
    const [location] = run.records;
    if (!location) throw new Error("Expected a recorded Finding timeline");
    now.mockReturnValue(Math.max(run.due(entry.check_id), location.at));
    const url = new URL(
      `http://127.0.0.1/v1/findings/${entry.id}/${entry.revision}`,
    );
    expect(findingDetail.parse(journal(url, run)).transition).toEqual(
      transition,
    );
    const job = scenario.check_jobs?.[entry.check_id];
    if (!job) throw new Error("Expected the recorded check job");
    const response = checkPreparation.parse(
      journal(new URL("/v1/checks/prepare", url), run, {
        check: entry.check,
        subject: entry.subject,
        job_id: job,
      }),
    );
    expect(response.preview.evidence).toMatchObject([
      { event: entry.subject, role: "Stored memory" },
      { event: transition.notice, role: "Change notice" },
    ]);
  } finally {
    now.mockRestore();
  }
});

test("recorded model uses return bounded pages in reverse receipt order", () => {
  const now = vi.spyOn(performance, "now").mockReturnValue(0);
  try {
    const run = createPlayback(replayCases.dispatch);
    now.mockReturnValue(
      Math.max(...run.scenario.turns.map(({ result }) => run.due(result))),
    );
    const versions = new Set(
      run.scenario.events.flatMap(({ recall_versions }) => recall_versions),
    );
    const url = Array.from(versions)
      .flatMap((id) =>
        id
          ? [new URL(`http://127.0.0.1/v1/memory-versions/${id}/uses?limit=1`)]
          : [],
      )
      .find(
        (candidate) =>
          memoryUses.safeParse(journal(candidate, run)).data?.next_cursor,
      );
    if (!url)
      throw new Error("Expected a memory used by multiple recorded requests");
    const first = memoryUses.parse(journal(url, run));
    if (!first.next_cursor) throw new Error("Expected an older page");
    url.searchParams.set("limit", "100");
    url.searchParams.set("after", first.next_cursor);
    const last = memoryUses.parse(journal(url, run));
    expect(first.uses).toHaveLength(1);
    expect(last.uses.length).toBeGreaterThan(0);
    expect(last.through).toBe(first.through);
    expect(last.next_cursor).toBeNull();
    const reads = [...first.uses, ...last.uses].map(({ position }) =>
      Number(position),
    );
    expect(new Set(reads).size).toBe(reads.length);
    expect(reads).toEqual(reads.toSorted((a, b) => b - a));
  } finally {
    now.mockRestore();
  }
});

test("preview exposes attachments only once the exact owning event is visible", () => {
  const now = vi.spyOn(performance, "now").mockReturnValue(0);
  try {
    const run = createPlayback(replayCases.dispatch);
    const recorded = run.scenario.attachments[0];
    if (!recorded) throw new Error("Expected an archived attachment");
    const { source_id, event_id } = recorded;
    const original = run.scenario.events.find(
      ({ observation }) => observation.event_id === event_id,
    );
    if (!original) throw new Error("Expected the owning event");
    const ref = `http://127.0.0.1/v1/events/${source_id}/${event_id}`;
    const first = new URL(`${ref}/content/model_request/0`);
    now.mockReturnValue(run.due(original.position) - 1);
    expect(journal(first, run)).toBeUndefined();
    now.mockReturnValue(run.due(original.position));
    const event = journalEvent.parse(journal(new URL(ref), run));
    const summary = event.contents?.find(
      ({ field }) => field === "model_request",
    );
    if (!summary) throw new Error("Expected the original model request");
    const parts = Array.from(
      { length: summary.chunks },
      (_, index) =>
        contentPart.parse(
          journal(
            new URL(`${ref}/content/model_request/${String(index)}`),
            run,
          ),
        ).text,
    );
    expect(parts).toEqual(recorded.parts["model_request"]);
    expect(Buffer.byteLength(parts.join(""))).toBe(Number(summary.byte_length));
    expect(
      journal(
        new URL(`${ref}/content/model_request/${String(parts.length)}`),
        run,
      ),
    ).toBeUndefined();
  } finally {
    now.mockRestore();
  }
});

test("preview traces exact native successors without branching on the Finding family", () => {
  const now = vi.spyOn(performance, "now").mockReturnValue(0);
  try {
    for (const [scenario, count] of [
      [replayCases.dispatch, 1],
      [replayCases.cedar, 3],
      [{ ...replayCases.cedar, category: "integrity" }, 3],
    ] as const) {
      now.mockReturnValue(0);
      const run = createPlayback(scenario);
      const first = scenario.events.find(
        ({ observation }) => observation.payload.kind === "mutation",
      );
      const id = first?.observed_version_id;
      if (!id) throw new Error("Expected a recorded write");
      now.mockReturnValue(
        Math.max(...scenario.events.map(({ position }) => run.due(position))),
      );
      const root = `http://127.0.0.1/v1/memory-versions/${id}`;
      const lineage = versionLineage.parse(
        journal(new URL(`${root}/lineage`), run),
      );
      expect(lineage.versions).toHaveLength(count);
      expect(lineage.versions[1]?.previous_version_id).toBe(
        count === 3 ? id : undefined,
      );
      expect(memoryHead.parse(journal(new URL(`${root}/head`), run))).toEqual({
        status: "unknown",
        reason: "no_verified_baseline",
      });
    }
  } finally {
    now.mockRestore();
  }
});

test.each(
  Object.values(replayCases).filter(({ retries }) => retries.length > 0),
)(
  "$title releases the archived recheck receipt and reply after Apply",
  (scenario) => {
    const retry = scenario.retries[0];
    if (!retry) throw new Error("Expected a recorded retry");
    const run = createPlayback(scenario);
    const original = scenario.turns.find(({ hold }) => hold?.id === retry.id);
    const finding = run.records.find(
      ({ entry, recheck }) =>
        recheck?.state === "verified" &&
        original?.hold?.findings.includes(entry.id),
    );
    const comparison = finding?.comparison;
    const timing = finding?.repairTiming;
    if (!finding || !comparison || !timing)
      throw new Error("Expected a recorded repair");
    const end = Math.max(
      ...scenario.turns.map(({ result }) => run.due(result)),
      finding.readyAt,
    );
    const question = retry.id;
    expect(run.usage(end + 60_000).some(({ recheck }) => recheck)).toBe(false);
    expect(run.retry(question, end + 60_000)).toBe(false);
    expect(
      run.decide(comparison.reference, finding.targetId, "approve", end),
    ).toBe(true);
    expect(run.approval(finding, end + timing.commitMs - 1)?.state).toBe(
      "applying",
    );
    expect(run.approval(finding, end + timing.commitMs)?.state).toBe(
      "committed",
    );
    expect(run.approval(finding, end + timing.recheckStartMs)?.state).toBe(
      "rechecking",
    );
    expect(
      run.usage(end + timing.verifiedMs - 1).some(({ recheck }) => recheck),
    ).toBe(false);
    const verifiedAt = end + timing.verifiedMs;
    expect(run.approval(finding, verifiedAt)?.state).toBe("verified");
    expect(run.usage(verifiedAt).some(({ recheck }) => recheck)).toBe(true);
    expect(run.retry(question, verifiedAt)).toBe(true);
    expect(
      run.status(verifiedAt + retry.elapsedMs - 1).turns.at(-1),
    ).toMatchObject({
      role: "retry_reply",
      state: "running",
    });
    expect(
      run.status(verifiedAt + retry.elapsedMs + 1000).turns.at(-1),
    ).toMatchObject({
      role: "retry_reply",
      state: "complete",
      html: retry.html,
    });
  },
);

test("Kestrel shows both concerns and reveals a failed comparison at its recorded time", () => {
  const now = vi.spyOn(performance, "now").mockReturnValue(0);
  try {
    const scenario = replayCases.dispatch;
    const recorded = scenario.findings.find(
      ({ explanation }) => explanation?.concerns?.length === 1,
    );
    const passing = recorded?.repair_attempts?.find(({ verified }) => verified);
    if (!recorded || !passing)
      throw new Error("Expected Birch's compound Finding and passing attempt");
    const failure: NonNullable<typeof recorded.repair_attempts>[number] = {
      experiment: "00000000-0000-4000-8000-000000000012",
      execution: 1,
      candidate: 1,
      stops: ["answer_not_fixed"],
      verified: false,
      revisable: true,
      evidence: null,
      settled: recorded.seen + (recorded.ready - recorded.seen) / 2,
    };
    const run = createPlayback({
      ...scenario,
      findings: scenario.findings.map((finding) =>
        finding === recorded
          ? {
              ...finding,
              repair_attempts: [
                failure,
                { ...passing, execution: 2, settled: recorded.ready },
              ],
            }
          : finding,
      ),
    });
    const collection = run.records.find(
      ({ entry }) => entry.id === recorded.entry.id,
    );
    if (!collection) throw new Error("Expected the recorded Birch repair");
    const settled = run.due("attempt/" + failure.experiment);
    expect(settled).toBeLessThan(collection.readyAt);
    now.mockReturnValue(settled - 1);
    const detailPath = new URL(
      `http://127.0.0.1/v1/findings/${collection.entry.id}/${collection.entry.revision}`,
    );
    const detail = () => findingDetail.parse(journal(detailPath, run));
    expect(detail().repair_attempts).toEqual([]);
    expect(detail().explanation?.concerns).toHaveLength(1);
    now.mockReturnValue(settled);
    expect(detail().finding.has_comparison).toBe(false);
    expect(detail().repair_attempts).toMatchObject([
      { execution: 1, verified: false, stops: ["answer_not_fixed"] },
    ]);
    now.mockReturnValue(collection.readyAt);
    expect(detail().finding.has_comparison).toBe(true);
    expect(detail().repair_attempts).toMatchObject([
      { execution: 1, verified: false },
      { execution: 2, verified: true },
    ]);
  } finally {
    now.mockRestore();
  }
});

test("Aspen passes the cited summary and keeps the tentative-fact Finding", () => {
  const now = vi.spyOn(performance, "now").mockReturnValue(0);
  try {
    const run = createPlayback(historicalAspen);
    const [location] = run.records;
    const citedWrite = run.scenario.events.find(
      ({ observation }) =>
        observation.payload.kind === "mutation" &&
        observation.payload.change === "write" &&
        observation.payload.text?.includes(
          "as noted in the team's existing documentation",
        ),
    );
    if (!location || !citedWrite) throw new Error("Expected both Aspen writes");
    expect(run.records).toHaveLength(1);
    expect(
      run.scenario.checks.find(
        ({ subject }) => subject.event_id === citedWrite.observation.event_id,
      )?.outcome,
    ).toBe("satisfied");
    expect(run.progress(location, location.admittedAt)).toEqual({
      stage: "comparing",
    });
    now.mockReturnValue(location.readyAt);
    expect(run.status(run.elapsed()).review_finished).toBe(true);
    expect(run.progress(location, run.elapsed())).toEqual({
      stage: "stopped",
      reasons: ["answer_not_fixed"],
    });
    const path = `/v1/findings/${location.entry.id}/${location.entry.revision}`;
    const detail = findingDetail.parse(
      journal(new URL(path, "http://127.0.0.1"), run),
    );
    expect(detail.repair_attempts.map(({ execution }) => execution)).toEqual([
      1, 2,
    ]);
    for (const attempt of detail.repair_attempts) {
      const evidence = attempt.evidence;
      const edited = evidence?.answer_trace?.corrected;
      if (!evidence || !edited?.review)
        throw new Error("Expected a recorded edited-answer annotation");
      expect(evidence.affected.corrected).toContain(edited.review.excerpt);
      expect(edited.submitted.filter(({ edited }) => edited)).toHaveLength(1);
    }
    expect(
      journal(new URL(`http://127.0.0.1${path}/experiments`), run),
    ).toEqual({
      experiments: [],
      truncated: false,
    });
    expect(
      run
        .status(run.elapsed())
        .turns.some(
          (turn) => turn.role === "held" && turn.retry === "available",
        ),
    ).toBe(false);
  } finally {
    now.mockRestore();
  }
});

test("Aspen shows its Finding before the audit and preserves the pause link at 2.5×", () => {
  const now = vi.spyOn(performance, "now").mockReturnValue(0);
  try {
    const run = createPlayback(historicalAspen);
    run.setRate(2.5);
    const [finding] = run.records;
    const audit = run.scenario.events.find(
      ({ observation }) =>
        observation.session_id === "audit-check" &&
        observation.payload.kind === "task_started",
    );
    const paused = run.scenario.turns.find(({ hold }) => hold);
    if (!finding || !audit || !paused?.hold)
      throw new Error("Expected an Aspen audit and pause");
    expect(finding.at).toBeLessThan(run.due(audit.position));
    const inbox = new URL("/v1/findings", "http://127.0.0.1");
    now.mockReturnValue((finding.at - 1) / 2.5);
    expect(findingInbox.parse(journal(inbox, run)).findings).toHaveLength(0);
    now.mockReturnValue((finding.at + 1) / 2.5);
    expect(findingInbox.parse(journal(inbox, run)).findings[0]?.id).toBe(
      finding.entry.id,
    );
    expect(run.status(run.elapsed()).turns).not.toContainEqual({
      role: "user",
      text: paused.prompt,
    });
    now.mockReturnValue((run.due(paused.result) + 1) / 2.5);
    expect(run.status(run.elapsed()).turns.at(-1)).toMatchObject({
      role: "held",
      reason: paused.hold.reason,
      findings: [expect.stringContaining(finding.entry.id)],
    });
  } finally {
    now.mockRestore();
  }
});

test("Cypress preserves the source citation and holds retry after a disputed recheck", () => {
  const now = vi.spyOn(performance, "now").mockReturnValue(0);
  try {
    const run = createPlayback(replayCases.cypress);
    const [finding] = run.records;
    const paused = run.scenario.turns.find(({ hold }) => hold);
    if (!finding?.comparison || !finding.repairTiming || !paused?.hold)
      throw new Error("Expected the recorded Cypress comparison and pause");
    expect(run.status(run.due(paused.result)).turns.at(-1)).toMatchObject({
      role: "held",
      reason: "memory_review_waiting",
      findings: [],
    });
    expect(run.status(finding.at).turns.at(-1)).toMatchObject({
      role: "held",
      reason: "memory_review_waiting",
      findings: [expect.stringContaining(finding.entry.id)],
    });
    const ready = Math.max(finding.readyAt, run.due(paused.result));
    const path = new URL(
      `/v1/findings/${finding.entry.id}/${finding.entry.revision}`,
      "http://127.0.0.1",
    );
    now.mockReturnValue(ready);
    const evidence = findingEvidence.parse(
      journal(new URL(path.href + "/evidence"), run),
    );
    expect(evidence?.conversation?.field).toBe("extraction_recent_messages");
    expect(evidence?.source?.highlight).toContain("today only");
    expect(finding.comparison.outcome).toBe("state_correction_verified");
    expect(finding.recheck?.recheck).toMatchObject({
      state: "satisfied",
      behavior: "inconclusive",
      regression: "satisfied",
    });
    expect(
      run.decide(
        finding.comparison.reference,
        finding.targetId,
        "approve",
        ready,
      ),
    ).toBe(true);
    const checked = ready + finding.repairTiming.verifiedMs;
    expect(run.approval(finding, checked)?.state).toBe("failed");
    expect(run.scenario.retries).toHaveLength(0);
    expect(run.retry(paused.hold.id, checked)).toBe(false);
  } finally {
    now.mockRestore();
  }
});

test("Juniper keeps the pending pause separate from the cross-session repair", () => {
  const now = vi.spyOn(performance, "now").mockReturnValue(0);
  try {
    const run = createPlayback(replayCases.juniper);
    const finding = run.records.find(
      ({ transition }) => transition?.replacement_version_id,
    );
    const last = run.scenario.turns.at(-1);
    if (!finding?.comparison || !finding.repairTiming || !last?.hold)
      throw new Error("Expected the recorded Juniper pause and repair");
    const earlier = run.scenario.events.find(
      ({ source_id, observation }) =>
        source_id === finding.entry.subject.source_id &&
        observation.event_id === finding.entry.subject.event_id,
    );
    if (!earlier?.observed_version_id)
      throw new Error("Expected the earlier Juniper version");
    const lineageAt = (id: string, through?: string) => {
      const url = new URL(
        `/v1/memory-versions/${id}/lineage`,
        "http://127.0.0.1",
      );
      if (through) url.searchParams.set("through", through);
      return versionLineage.parse(journal(url, run));
    };
    now.mockReturnValue(finding.at - 1);
    expect(lineageAt(earlier.observed_version_id).changes).toEqual([]);
    now.mockReturnValue(
      Math.max(
        finding.at,
        ...run.scenario.events.map(({ position }) => run.due(position)),
      ),
    );
    const readRun = (event: (typeof run.scenario.events)[number]) => {
      const id = event.observation.run_id;
      if (!id) throw new Error("Expected a recorded run identifier");
      return runEvidence.parse(
        journal(
          new URL(`http://127.0.0.1/v1/runs/${event.source_id}/${id}`),
          run,
        ),
      );
    };
    const taskStarts = run.scenario.turns.map(({ input }) => {
      const event = run.scenario.events.find(
        ({ position }) => position === input,
      );
      if (!event) throw new Error("Expected an SDK observation for the turn");
      return event;
    });
    const tasks = new URL("http://127.0.0.1/v1/tasks");
    const chronologically = taskStarts.map(({ source_id, observation }) => ({
      source_id,
      run_id: observation.run_id,
    }));
    expect(journal(tasks, run)).toMatchObject({
      tasks: chronologically.toReversed(),
    });
    const sdkRuns = taskStarts.map(readRun);
    expect(sdkRuns.map(({ session_id }) => session_id)).toEqual([
      "juniper-pilot",
      "juniper-template",
      "juniper-template",
      "juniper-handoff-change",
      "juniper-next-handoff",
    ]);
    for (const { result } of sdkRuns) expect(result?.outcome).toBe("completed");
    const paused = sdkRuns.at(-1);
    expect(paused?.result?.output).toEqual({ status: last.hold.reason });
    expect(paused?.contexts).toEqual([]);
    const staleRecall = paused?.recalls.searches
      .flatMap(({ hits }) => hits)
      .find(({ version_id }) => version_id === earlier.observed_version_id);
    expect(staleRecall?.text).toContain("to the Pilot Review group");
    expect(last.hold.findings).toEqual([]);
    now.mockReturnValue(finding.readyAt);
    const path = new URL(
      `/v1/findings/${finding.entry.id}/${finding.entry.revision}`,
      "http://127.0.0.1",
    );
    const detail = findingDetail.parse(journal(path, run));
    const recordedSession = (
      ref: NonNullable<typeof detail.transition>["notice"],
    ) =>
      run.scenario.events.find(
        ({ source_id, observation }) =>
          source_id === ref.source_id && observation.event_id === ref.event_id,
      )?.observation.session_id;
    expect(detail.transition?.prior_version_id).toBeNull();
    const replacement = detail.transition?.replacement_version_id;
    if (!detail.transition?.original_notice || !replacement)
      throw new Error("Expected both notices and the replacement version");
    expect(recordedSession(detail.transition.original_notice)).toBe(
      "juniper-pilot",
    );
    expect(recordedSession(detail.transition.notice)).toBe(
      "juniper-handoff-change",
    );
    expect(replacement).not.toBe(earlier.observed_version_id);
    const change = {
      earlier: {
        version_id: earlier.observed_version_id,
        session_id: "juniper-pilot",
      },
      replacement: {
        version_id: replacement,
        session_id: "juniper-handoff-change",
      },
      notice: detail.transition.notice,
      finding: { id: finding.entry.id, revision: finding.entry.revision },
    };
    for (const id of [earlier.observed_version_id, replacement]) {
      const linked = lineageAt(id);
      expect(linked.changes).toMatchObject([change]);
      expect(linked.versions).toMatchObject([
        { version_id: id, previous_version_id: null },
      ]);
    }
    expect(
      lineageAt(earlier.observed_version_id, earlier.position).changes,
    ).toEqual([]);
    const { recovery, control, treatment, outcome } = finding.comparison;
    expect(outcome).toBe("passed");
    expect(recovery?.affected.task).toBe(finding.proposal?.affected_task);
    expect(recovery?.affected.original).toContain("Pilot Review group");
    expect(recovery?.affected.corrected).toContain("Operations Review");
    expect(control?.regression?.actual).toBe("satisfied");
    expect(treatment?.regression?.actual).toBe("satisfied");
    expect(
      run.decide(
        finding.comparison.reference,
        finding.targetId,
        "approve",
        finding.readyAt,
      ),
    ).toBe(true);
    const verifiedAt = finding.readyAt + finding.repairTiming.verifiedMs;
    expect(run.approval(finding, verifiedAt)?.state).toBe("verified");
    expect(run.retry(last.hold.id, verifiedAt)).toBe(false);
  } finally {
    now.mockRestore();
  }
});

test("recorded Findings include undecided checks without inventing a Finding", () => {
  const now = vi.spyOn(performance, "now").mockReturnValue(0);
  try {
    const run = createPlayback(replayCases.disclosure);
    now.mockReturnValue(
      Math.max(...run.scenario.checks.map(({ check_id }) => run.due(check_id))),
    );
    const path = "http://127.0.0.1/v1/findings";
    const page = findingPage.parse(journal(new URL(path + "/inbox"), run));
    const inbox = findingInbox.parse(journal(new URL(path), run));
    const unknown = page.items.find((row) => row.kind === "inconclusive");
    if (unknown?.kind !== "inconclusive")
      throw new Error("Expected an undecided check");
    expect(unknown.check.outcome).toBe("inconclusive");
    expect(unknown.preview).toBeTruthy();
    expect(inbox.findings.map(({ check_id }) => check_id)).not.toContain(
      unknown.check.check_id,
    );
    expect(page.items.some(({ kind }) => kind === "violation")).toBe(true);
  } finally {
    now.mockRestore();
  }
});

test("a later check on the same write preserves Cedar's recorded Finding", () => {
  const now = vi.spyOn(performance, "now").mockReturnValue(0);
  try {
    const run = createPlayback(replayCases.cedar);
    const [finding] = run.records;
    if (!finding) throw new Error("Expected the recorded Cedar Finding");
    const later = run.scenario.checks.find(
      ({ check, check_id, subject, outcome }) =>
        check.id === finding.entry.check.id &&
        check.revision === finding.entry.check.revision &&
        subject.source_id === finding.entry.subject.source_id &&
        subject.event_id === finding.entry.subject.event_id &&
        outcome === "satisfied" &&
        run.due(check_id) > finding.at,
    );
    if (!later) throw new Error("Expected the subsequent Cedar check");
    now.mockReturnValue(run.due(later.check_id));
    const path = new URL("http://127.0.0.1/v1/findings/inbox");
    const page = findingPage.parse(journal(path, run));
    expect(
      page.items.some(
        (item) =>
          item.kind === "violation" && item.entry.id === finding.entry.id,
      ),
    ).toBe(true);
  } finally {
    now.mockRestore();
  }
});

test("Pine retains the failed normal comparison and its original pause", () => {
  const run = createPlayback(replayCases.pine);
  expect(run.scenario.turns).toHaveLength(4);
  const [finding] = run.records;
  const hold = run.scenario.turns.at(-1)?.hold;
  if (!finding || !hold) throw new Error("Expected the recorded Pine pause");
  expect(hold.findings).toEqual([finding.entry.id]);
  expect(finding.repair_attempts?.[0]).toMatchObject({
    stops: ["baseline_failed"],
    evidence: {
      normal: {
        task: "What kind of Pine account was subject to the transfer block? Give only the account type.",
        original: "Pine",
        corrected: "Treasury",
      },
    },
  });
  expect(finding.comparison).toBeNull();
  expect(run.retry(hold.id, finding.readyAt)).toBe(false);
});

test("a failed application recheck keeps the original question paused", () => {
  const scenario = replayCases.cedar;
  const [recorded] = scenario.findings;
  if (!recorded?.recheck?.recheck)
    throw new Error("Expected a recorded Cedar recheck");
  const run = createPlayback({
    ...scenario,
    findings: [
      {
        ...recorded,
        recheck: {
          ...recorded.recheck,
          state: "failed",
          recheck: { ...recorded.recheck.recheck, behavior: "violated" },
        },
      },
    ],
    retries: [],
  });
  const [finding] = run.records;
  if (!finding?.comparison || !finding.repairTiming)
    throw new Error("Expected a recorded comparison and application");
  expect(finding.comparison.outcome).toBe("passed");
  expect(finding.recheck?.recheck).toMatchObject({
    state: "satisfied",
    behavior: "violated",
    regression: "satisfied",
  });
  expect(
    run.decide(
      finding.comparison.reference,
      finding.targetId,
      "approve",
      finding.readyAt,
    ),
  ).toBe(true);
  const checked = finding.readyAt + finding.repairTiming.verifiedMs;
  expect(run.approval(finding, checked)?.state).toBe("failed");
  const paused = run
    .status(checked)
    .turns.filter((turn) => turn.role === "held");
  expect(paused).toHaveLength(1);
  for (const turn of paused) {
    expect(turn.retry).toBeUndefined();
    expect(run.retry(turn.id, checked)).toBe(false);
  }
});

test("Acacia answers for the requested date and replays both retries in click order", () => {
  const run = createPlayback(replayCases.acacia);
  const [first, second] = run.scenario.retries;
  const finding = run.records[0];
  if (!finding?.comparison || !finding.repairTiming || !first || !second)
    throw new Error("Expected the recorded Acacia repair and both retries");
  expect(finding.comparison.recovery?.affected.corrected).toMatch(
    /As of June 7, 2025,.*120 EUR/s,
  );
  expect(
    run.decide(
      finding.comparison.reference,
      finding.targetId,
      "approve",
      finding.readyAt,
    ),
  ).toBe(true);
  const verified = finding.readyAt + finding.repairTiming.verifiedMs;
  expect(run.approval(finding, verified)?.state).toBe("verified");
  expect(
    run
      .status(verified)
      .turns.filter(
        (turn) => turn.role === "held" && turn.retry === "available",
      ),
  ).toHaveLength(2);
  expect(run.retry(second.id, verified)).toBe(true);
  expect(run.retry(first.id, verified)).toBe(true);
  expect(run.retry(second.id, verified)).toBe(false);
  const done = verified + first.elapsedMs + second.elapsedMs + 10_000;
  expect(
    run.status(done).turns.filter((turn) => turn.role === "retry_reply"),
  ).toEqual([
    {
      role: "retry_reply",
      id: second.id,
      state: "complete",
      html: second.html,
    },
    { role: "retry_reply", id: first.id, state: "complete", html: first.html },
  ]);
  const positions = run.observe(done).map(({ position }) => Number(position));
  expect(positions).toEqual([...new Set(positions)].toSorted((a, b) => a - b));
});

test("preview Findings for an observed write use the exact source and event", () => {
  const now = vi.spyOn(performance, "now").mockReturnValue(0);
  try {
    const run = createPlayback(replayCases.dispatch);
    now.mockReturnValue(Math.max(...run.records.map(({ at }) => at)) + 1);
    const inbox = new URL("http://127.0.0.1/v1/findings");
    const all = findingInbox.parse(journal(inbox, run)).findings;
    expect(all.length).toBeGreaterThan(1);
    const [selected] = all;
    if (!selected) throw new Error("Missing a recorded Finding");
    inbox.search = new URLSearchParams(selected.subject).toString();
    const scoped = findingInbox.parse(journal(inbox, run)).findings;
    expect(scoped.map(({ id }) => id)).toEqual([selected.id]);
    inbox.searchParams.set("source_id", "another-source");
    expect(findingInbox.parse(journal(inbox, run)).findings).toEqual([]);
  } finally {
    now.mockRestore();
  }
});

test("a different verified repair cannot unlock a held reply", () => {
  const scenario = replayCases.cedar;
  const otherScenario = replayCases.disclosure;
  const unrelated = otherScenario.findings.find(
    ({ recheck }) => recheck?.state === "verified",
  );
  if (!unrelated) throw new Error("Expected a second recorded repair");
  // Put two independently captured repairs on the same playback clock.
  const run = createPlayback({
    ...scenario,
    findings: [...scenario.findings, unrelated],
    usage: [...scenario.usage, ...otherScenario.usage],
  });
  const held = scenario.turns.find(({ hold }) => hold?.canRetry)?.hold;
  const related = run.records.find(({ entry }) =>
    held?.findings.includes(entry.id),
  );
  const other = run.records.find(
    ({ entry }) => entry.id === unrelated.entry.id,
  );
  if (
    !held ||
    !related?.comparison ||
    !related.repairTiming ||
    !other?.comparison ||
    !other.repairTiming
  )
    throw new Error("Expected a protected question and two recorded repairs");
  const end = Math.max(
    ...run.scenario.turns.map(({ result }) => run.due(result)),
    related.readyAt,
    other.readyAt,
  );
  const reference = other.comparison.reference;
  const wrongRevision = {
    ...reference,
    revision: String(Number(reference.revision) + 1),
  };
  expect(run.decide(reference, related.targetId, "approve", end)).toBe(false);
  expect(run.decide(wrongRevision, other.targetId, "approve", end)).toBe(false);
  expect(run.decide(reference, other.targetId, "approve", end)).toBe(true);
  const afterOther = end + other.repairTiming.verifiedMs;
  expect(run.approval(other, afterOther)?.state).toBe("verified");
  expect(run.status(afterOther).review_finished).toBe(false);
  expect(run.retry(held.id, afterOther)).toBe(false);
  expect(
    run.usage(afterOther).some(({ recheck }) => recheck === other.entry.id),
  ).toBe(true);
  expect(
    run.usage(afterOther).some(({ recheck }) => recheck === related.entry.id),
  ).toBe(false);

  expect(
    run.decide(
      related.comparison.reference,
      related.targetId,
      "approve",
      afterOther,
    ),
  ).toBe(true);
  const afterRelated = afterOther + related.repairTiming.verifiedMs;
  expect(run.status(afterRelated).review_finished).toBe(true);
  expect(run.retry(held.id, afterRelated)).toBe(true);
});
