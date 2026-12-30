import { expect, test, vi } from "vitest";
import { journal } from "../../demo/journal.ts";
import { createPlayback } from "../../demo/playback.ts";
import { replayCases } from "../../demo/scenarios.ts";
import {
  checkPreparation,
  pendingChecks,
} from "../../src/journal/evidence/check.ts";
import { contentPart } from "../../src/journal/evidence/content.ts";
import { journalEvent } from "../../src/journal/evidence/event.ts";
import { findingInbox } from "../../src/journal/evidence/finding.ts";
import {
  memoryHead,
  memoryUses,
  versionLineage,
} from "../../src/journal/evidence/memory.ts";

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
    run.setRate(1.5);
    now.mockReturnValue(2800);
    expect(run.elapsed()).toBe(2600);
    run.setRate(1);
    now.mockReturnValue(3000);
    expect(run.elapsed()).toBe(2800);
  } finally {
    now.mockRestore();
  }
});

test.each(Object.values(replayCases))(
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

test.each(Object.values(replayCases))(
  "$title reopens recorded checks at their original evidence boundary",
  (scenario) => {
    const now = vi.spyOn(performance, "now").mockReturnValue(0);
    try {
      const run = createPlayback(scenario);
      const queue = new URL("http://127.0.0.1/v1/checks/pending");
      const prepare = new URL("http://127.0.0.1/v1/checks/prepare");
      for (const recorded of scenario.checks) {
        const selection = { check: recorded.check, subject: recorded.subject };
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

test("recorded model uses return bounded pages in reverse receipt order", () => {
  const now = vi.spyOn(performance, "now").mockReturnValue(0);
  try {
    const run = createPlayback(replayCases.dispatch);
    now.mockReturnValue(
      Math.max(...run.scenario.turns.map(({ result }) => run.due(result))),
    );
    const id = "97e26bde-2652-4be6-a49a-a59f15f0c21f";
    const url = new URL(
      `http://127.0.0.1/v1/memory-versions/${id}/uses?limit=3`,
    );
    const first = memoryUses.parse(journal(url, run));
    if (!first.next_cursor) throw new Error("Expected an older page");
    url.searchParams.set("after", first.next_cursor);
    const last = memoryUses.parse(journal(url, run));
    expect(first.uses).toHaveLength(3);
    expect(last.uses).toHaveLength(3);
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

test.each(Object.values(replayCases).filter(({ retry }) => retry !== null))(
  "$title releases the archived recheck receipt and reply after Apply",
  (scenario) => {
    const retry = scenario.retry;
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

test("a verified Birch repair cannot unlock Kestrel's held reply", () => {
  const run = createPlayback(replayCases.dispatch);
  const held = run.scenario.turns.find(
    ({ hold }) => hold?.findings.length,
  )?.hold;
  const dispatch = run.records.find(({ entry }) =>
    held?.findings.includes(entry.id),
  );
  const collection = run.records.find(
    ({ entry }) => !held?.findings.includes(entry.id),
  );
  if (
    !held ||
    !dispatch?.comparison ||
    !dispatch.repairTiming ||
    !collection?.comparison ||
    !collection.repairTiming
  )
    throw new Error("Expected a protected question and two recorded repairs");
  const end = Math.max(
    ...run.scenario.turns.map(({ result }) => run.due(result)),
    dispatch.readyAt,
    collection.readyAt,
  );
  const reference = collection.comparison.reference;
  const wrongRevision = {
    ...reference,
    revision: String(Number(reference.revision) + 1),
  };
  expect(run.decide(reference, dispatch.targetId, "approve", end)).toBe(false);
  expect(run.decide(wrongRevision, collection.targetId, "approve", end)).toBe(
    false,
  );
  expect(run.decide(reference, collection.targetId, "approve", end)).toBe(true);
  const afterCollection = end + collection.repairTiming.verifiedMs;
  expect(run.approval(collection, afterCollection)?.state).toBe("verified");
  expect(run.status(afterCollection).review_finished).toBe(false);
  expect(run.retry(held.id, afterCollection)).toBe(false);
  expect(
    run
      .usage(afterCollection)
      .some(({ recheck }) => recheck === collection.entry.id),
  ).toBe(true);
  expect(
    run
      .usage(afterCollection)
      .some(({ recheck }) => recheck === dispatch.entry.id),
  ).toBe(false);

  expect(
    run.decide(
      dispatch.comparison.reference,
      dispatch.targetId,
      "approve",
      afterCollection,
    ),
  ).toBe(true);
  const afterDispatch = afterCollection + dispatch.repairTiming.verifiedMs;
  expect(run.status(afterDispatch).review_finished).toBe(true);
  expect(run.retry(held.id, afterDispatch)).toBe(run.scenario.retry !== null);
});
