import { z } from "zod";
import {
  checkReference,
  type CheckApproval,
  type CheckPreparation,
  type CheckResult,
} from "../src/journal/evidence/check.ts";
import type { FindingDetail } from "../src/journal/evidence/finding.ts";
import {
  eventReference,
  opaqueReference,
} from "../src/journal/evidence/references.ts";
import type { CapturedText } from "../src/journal/evidence/schema";
import { reference, type Playback } from "./playback.ts";
import type { RecordedEvent } from "./scenarios.ts";

const selection = z.strictObject({
  check: checkReference,
  subject: eventReference,
  job_id: opaqueReference.optional(),
});

function evidenceFor(
  write: RecordedEvent,
  events: RecordedEvent[],
  transition?: FindingDetail["transition"],
) {
  const evidence: CheckPreparation["preview"]["evidence"] = [];
  const payload = write.observation.payload;

  function append(event: RecordedEvent, role: string, value: CapturedText) {
    const text = "text" in value ? value.text : null;
    evidence.push({
      event: reference(event),
      role,
      slot: evidence.length,
      bytes: text === null ? 0 : Buffer.byteLength(text),
      text,
      truncated: value.status === "truncated",
    });
  }

  if (payload.kind === "context_use") {
    append(write, "Current Request", payload.request);
    payload.memories.forEach((memory, index) => {
      append(write, `Submitted Memory ${String(index + 1)}`, memory.injected);
    });
    return evidence;
  }
  if (payload.kind !== "mutation") return evidence;

  function memory(event: RecordedEvent, role: string) {
    const observed = event.observation.payload;
    if (observed.kind === "mutation" && observed.text !== null)
      append(event, role, { status: "available", text: observed.text });
  }

  const extraction = payload.extraction_event_id;
  if (extraction) {
    memory(write, "Stored memory");
    const event = events.find(
      ({ source_id, observation }) =>
        source_id === write.source_id && observation.event_id === extraction,
    );
    const operation = event?.observation.payload;
    if (
      event &&
      operation?.kind === "operation" &&
      operation.name === "extract"
    ) {
      append(event, "New Messages", operation.inputs.new_messages);
      append(event, "Last k Messages", operation.inputs.recent_messages);
      append(
        event,
        "Recently Extracted Memories",
        operation.inputs.existing_memories,
      );
    }
  } else {
    const previous = events.find(
      ({ source_id, observed_version_id, observation }) =>
        source_id === write.source_id &&
        (transition
          ? transition.prior_version_id !== null &&
            observed_version_id === transition.prior_version_id
          : observation.event_id === write.previousEventId),
    );
    if (previous) memory(previous, "Previous version");
    memory(
      write,
      previous
        ? "Updated memory"
        : transition
          ? "Stored memory"
          : "Initial memory",
    );
    const notice = transition?.notice;
    const start = events.find(
      ({ source_id, observation }) =>
        observation.payload.kind === "task_started" &&
        (notice
          ? source_id === notice.source_id &&
            observation.event_id === notice.event_id
          : observation.run_id === write.observation.run_id &&
            observation.session_id === write.observation.session_id),
    );
    if (start?.observation.payload.kind === "task_started")
      append(start, "Change notice", start.observation.payload.input);
  }
  return evidence;
}

/** Reopen the available evidence at a recorded check's cut without scheduling work. */
export function prepareRecordedCheck(
  body: unknown,
  approvals: readonly CheckApproval[],
  visible: CheckResult[],
  events: RecordedEvent[],
  run: Playback | undefined,
): CheckPreparation | undefined {
  const request = selection.safeParse(body);
  if (!request.success || !run) return undefined;
  const { check, subject, job_id } = request.data;
  const approval = approvals.find(
    (item) =>
      item.check.id === check.id &&
      item.check.revision === check.revision &&
      item.source_id === subject.source_id,
  );
  const latest = events.at(-1);
  if (!latest) return undefined;
  const recorded = run.scenario.checks.findLast(
    (item) =>
      item.check.id === check.id &&
      item.check.revision === check.revision &&
      item.subject.source_id === subject.source_id &&
      item.subject.event_id === subject.event_id &&
      (job_id === undefined ||
        run.scenario.check_jobs?.[item.check_id] === job_id) &&
      BigInt(item.through) <= BigInt(latest.position),
  );
  if (!approval || !recorded) return undefined;
  const frozen = events.filter(
    ({ position }) => BigInt(position) <= BigInt(recorded.through),
  );
  const write = frozen.find(
    ({ source_id, observation }) =>
      source_id === subject.source_id &&
      observation.event_id === subject.event_id,
  );
  if (!write) return undefined;
  const transition = run.scenario.findings.find(
    ({ entry }) => entry.check_id === recorded.check_id,
  )?.transition;
  const result = visible.find(({ check_id }) => check_id === recorded.check_id);
  const job = run.scenario.check_jobs?.[recorded.check_id] ?? null;
  const gaps = result?.gaps ?? [];
  return {
    check: approval,
    subject,
    current: null,
    reusable: [],
    can_run: false,
    attestation_allowed: false,
    empty_reference_allowed: false,
    gaps,
    registration: {
      // The archive retains the result ID, but not the original registration ID.
      id: `recorded/${recorded.check_id}`,
      input: result?.input ?? null,
      check_id: result?.check_id ?? null,
      job_id: result ? null : job,
      status: result ? "evaluated" : "pending",
    },
    review: null,
    preview: {
      subject,
      through: recorded.through,
      review_bytes: 0,
      requests: 0,
      evidence: evidenceFor(write, frozen, transition),
      gaps,
    },
  };
}
