import { randomUUID } from "node:crypto";
import type { Event } from "../src/journal/evidence/event";
import type {
  ExperimentReport,
  RepairApproval,
} from "../src/journal/evidence/experiment";
import type { FindingDetail } from "../src/journal/evidence/finding";
import type { Version } from "../src/journal/evidence/memory";
import type { RecordedFinding, ReplayCase } from "./scenarios.ts";

type Progress = FindingDetail["finding"]["investigation"];
type Decision = { value: "approve" | "decline"; at: number; expiresAt: string };

type Turn =
  | { role: "user"; text: string; retry_of?: string }
  | { role: "assistant"; html: string }
  | {
      role: "held";
      id: string;
      reason: string;
      findings: string[];
      retry?: "available" | "running" | "complete";
    }
  | {
      role: "retry_reply";
      id: string;
      state: "running" | "complete";
      html: string;
    };

/** Source IDs from the archived intake Journal. */
export const sources = {
  backend: "intake-backend",
  execution: "intake-execution",
};

/** Playback rates available in the recorded REPLAY. */
export const playbackRates = [1, 1.5, 2, 2.5] as const;
type PlaybackRate = (typeof playbackRates)[number];

function timestamp(received: string) {
  return Date.parse(
    received.includes(" ") ? received.replace(" ", "T") + "Z" : received,
  );
}

/** Link back to the original recorded event. */
export function reference(event: Event) {
  return { source_id: event.source_id, event_id: event.observation.event_id };
}

function clock(scenario: ReplayCase) {
  const marker = (key: string, at: number) => ({ key, at });
  const stamps = [
    ...scenario.events.map(({ position, received_at }) =>
      marker(position, timestamp(received_at)),
    ),
    ...scenario.usage.flatMap(({ at, recheck }, index) =>
      recheck ? [] : [marker("usage/" + String(index), at * 1000)],
    ),
    ...scenario.checks.map(({ check_id, checked_at }) =>
      marker(check_id, timestamp(checked_at)),
    ),
    ...scenario.findings.flatMap(
      ({ entry, seen, ready, proposed, reviewed, admitted, captured }) => [
        marker(entry.id, seen * 1000),
        marker(entry.id + "/proposal", proposed * 1000),
        marker(entry.id + "/review", reviewed * 1000),
        marker(entry.id + "/run", admitted * 1000),
        marker(entry.id + "/evaluation", captured * 1000),
        marker(entry.id + "/comparison", ready * 1000),
      ],
    ),
  ].sort((a, b) => a.at - b.at);

  const origin = stamps[0]?.at ?? 0;
  const schedule = new Map(stamps.map(({ key, at }) => [key, at - origin]));
  return function due(key: string) {
    return schedule.get(key) ?? Number.POSITIVE_INFINITY;
  };
}

/** Play back one archive, holding the recorded repair and retry behind the UI decisions. */
export function createPlayback(scenario: ReplayCase) {
  let rate: PlaybackRate = 1;
  let anchor = performance.now();
  let playedAtAnchor = 0;
  function elapsed(now = performance.now()) {
    return playedAtAnchor + (now - anchor) * rate;
  }

  const id = randomUUID();
  const due = clock(scenario);
  const records = scenario.findings.map((finding) => ({
    ...finding,
    targetId: randomUUID(),
    at: due(finding.entry.id),
    readyAt: due(finding.entry.id + "/comparison"),
    proposalAt: due(finding.entry.id + "/proposal"),
    reviewedAt: due(finding.entry.id + "/review"),
    admittedAt: due(finding.entry.id + "/run"),
    evaluatedAt: due(finding.entry.id + "/evaluation"),
  }));
  const decisions = new Map<string, Decision>();
  let retriedAt: number | undefined;
  const finalTurn = scenario.turns.at(-1);
  const endAt = finalTurn ? due(finalTurn.result) : 0;
  const recordedRetry = scenario.retry;
  const repeated = scenario.turns.find(
    ({ hold }) => hold?.canRetry && hold.id === recordedRetry?.id,
  );
  const retryFinding = records.find(
    ({ entry, recheck }) =>
      recheck?.state === "verified" &&
      repeated?.hold?.findings.includes(entry.id),
  );
  const retryOrigin = recordedRetry?.events.find(
    ({ observation }) => observation.payload.kind === "task_started",
  );
  if (recordedRetry && !retryOrigin)
    throw new Error("The retry recording has no task start");
  const retryStartedAt = retryOrigin ? timestamp(retryOrigin.received_at) : 0;
  const retryEvents = recordedRetry
    ? recordedRetry.events.map((event) => ({
        event,
        at:
          recordedRetry.readyMs +
          Math.max(0, timestamp(event.received_at) - retryStartedAt),
      }))
    : [];
  const retryEnd = Math.max(
    recordedRetry?.elapsedMs ?? 0,
    ...retryEvents.map(({ at }) => at),
  );

  function approval(
    finding: RecordedFinding,
    elapsed: number,
  ): RepairApproval | undefined {
    const decision = decisions.get(finding.entry.id);
    const timing = finding.repairTiming;
    if (decision?.value !== "approve" || !finding.recheck || !timing)
      return undefined;
    const wait = elapsed - decision.at;
    const state =
      wait < timing.commitMs
        ? "applying"
        : wait < timing.recheckStartMs
          ? "committed"
          : "rechecking";
    const expires_at = decision.expiresAt;
    return wait >= timing.verifiedMs
      ? { ...finding.recheck, expires_at }
      : {
          state,
          expires_at,
          target_label: finding.recheck.target_label,
        };
  }

  function progress(
    finding: (typeof records)[number],
    elapsed: number,
  ): Progress {
    if (elapsed < finding.readyAt) {
      if (elapsed < finding.proposalAt) return { stage: "investigating" };
      if (elapsed < finding.reviewedAt) return { stage: "reviewing_tasks" };
      if (elapsed < finding.admittedAt) return { stage: "awaiting_comparison" };
      if (elapsed < finding.evaluatedAt) return { stage: "comparing" };
      return { stage: "evaluating" };
    }
    return findingDetailProgress(finding.stops);
  }

  function status(elapsed: number) {
    const played: Turn[] = [];
    const retryComplete =
      retriedAt !== undefined && elapsed >= retriedAt + retryEnd;
    const verified =
      retryFinding && approval(retryFinding, elapsed)?.state === "verified";
    for (const { prompt, html, input, result, hold } of scenario.turns) {
      if (elapsed < due(input)) break;
      played.push({ role: "user", text: prompt });
      if (elapsed < due(result)) break;
      if (html !== undefined) played.push({ role: "assistant", html });
      if (!hold) continue;
      const found = records.filter(
        ({ entry, at }) => hold.findings.includes(entry.id) && elapsed >= at,
      );
      const retry =
        retriedAt !== undefined && hold.canRetry
          ? retryComplete
            ? "complete"
            : "running"
          : elapsed >= endAt && verified && hold.canRetry
            ? "available"
            : undefined;
      played.push({
        role: "held",
        id: hold.id,
        reason: found.length ? "memory_review_pending" : hold.reason,
        findings: found.map(
          ({ entry }) =>
            "/findings?finding=" +
            encodeURIComponent(entry.id + "/" + entry.revision),
        ),
        ...(retry ? { retry } : {}),
      });
    }
    if (retriedAt !== undefined && repeated && recordedRetry)
      played.push(
        { role: "user", text: repeated.prompt, retry_of: recordedRetry.id },
        {
          role: "retry_reply",
          id: recordedRetry.id,
          state: retryComplete ? "complete" : "running",
          html: recordedRetry.html,
        },
      );
    return {
      title: scenario.title,
      rate,
      state:
        elapsed < endAt || (retriedAt !== undefined && !retryComplete)
          ? "running"
          : "complete",
      turns: played,
      review_finished: records.every((finding) => {
        if (elapsed < finding.readyAt) return false;
        const state = approval(finding, elapsed)?.state;
        return (
          !finding.recheck ||
          decisions.get(finding.entry.id)?.value === "decline" ||
          state === "verified" ||
          state === "failed"
        );
      }),
    };
  }

  return {
    scenario,
    id,
    records,
    due,
    approval,
    progress,
    status,
    elapsed,
    get rate() {
      return rate;
    },
    setRate(next: PlaybackRate) {
      const now = performance.now();
      playedAtAnchor = elapsed(now);
      anchor = now;
      rate = next;
    },
    observe(elapsed: number) {
      const retained = scenario.events.filter(
        ({ position }) => elapsed >= due(position),
      );
      const start = retriedAt;
      if (start === undefined) return retained;
      return retained.concat(
        retryEvents.flatMap(({ event, at }) =>
          elapsed - start >= at ? [event] : [],
        ),
      );
    },
    checks(elapsed: number) {
      return scenario.checks.filter(({ check_id }) => elapsed >= due(check_id));
    },
    usage(elapsed: number) {
      const rechecked = new Set(
        records.flatMap((finding) => {
          const state = approval(finding, elapsed)?.state;
          return state === "verified" || state === "failed"
            ? [finding.entry.id]
            : [];
        }),
      );
      return scenario.usage.filter(({ recheck }, index) =>
        recheck
          ? rechecked.has(recheck)
          : elapsed >= due("usage/" + String(index)),
      );
    },
    declined(finding: RecordedFinding) {
      return decisions.get(finding.entry.id)?.value === "decline";
    },
    decide(
      reference: ExperimentReport["reference"],
      targetId: string,
      value: Decision["value"],
      elapsed: number,
    ) {
      const finding = records.find(
        ({ comparison }) =>
          comparison?.reference.id === reference.id &&
          comparison.reference.revision === reference.revision,
      );
      if (
        !finding?.recheck ||
        finding.targetId !== targetId ||
        !finding.repairTiming ||
        elapsed < finding.readyAt ||
        decisions.has(finding.entry.id)
      )
        return false;
      decisions.set(finding.entry.id, {
        value,
        at: elapsed,
        expiresAt: String(Math.floor(Date.now() / 1000) + 600),
      });
      return true;
    },
    retry(id: string, elapsed: number) {
      if (
        recordedRetry?.id !== id ||
        elapsed < endAt ||
        retriedAt !== undefined ||
        !retryFinding ||
        approval(retryFinding, elapsed)?.state !== "verified"
      )
        return false;
      retriedAt = elapsed;
      return true;
    },
  };
}

function findingDetailProgress(stops: string[]): Progress {
  if (stops.includes("baseline_failed"))
    return { stage: "stopped", reasons: ["baseline_failed"] };
  return null;
}

/** One local playback and its visible archived receipts. */
export type Playback = ReturnType<typeof createPlayback>;

/** Index captured versions without adding links between separate Journals. */
export function versionsFrom(
  events: readonly ReplayCase["events"][number][],
): Version[] {
  const ids = new Map(
    events.map(({ source_id, observation, observed_version_id }) => [
      `${source_id}/${observation.event_id}`,
      observed_version_id,
    ]),
  );
  return events.flatMap(
    ({ source_id, observation, observed_version_id, previousEventId }) => {
      const value = observation.payload;
      if (
        !observed_version_id ||
        (value.kind !== "mutation" && value.kind !== "state_observed") ||
        value.native_id === null
      )
        return [];
      const prior = previousEventId
        ? ids.get(`${source_id}/${previousEventId}`)
        : undefined;
      return [
        {
          source_id,
          version_id: observed_version_id,
          native_id: value.native_id,
          text: value.text,
          captured_by: observation.event_id,
          ...(prior ? { previous_version_id: prior } : {}),
        },
      ];
    },
  );
}
