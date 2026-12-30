import { z } from "zod";
import {
  checkReference,
  type CheckApproval,
  type CheckPreparation,
  type CheckResult,
} from "../src/journal/evidence/check.ts";
import { eventReference } from "../src/journal/evidence/references.ts";
import type { CapturedText } from "../src/journal/evidence/schema";
import { reference, type Playback } from "./playback.ts";
import type { RecordedEvent } from "./scenarios.ts";

const selection = z.strictObject({
  check: checkReference,
  subject: eventReference,
});

function evidenceFor(write: RecordedEvent, events: RecordedEvent[]) {
  const evidence: CheckPreparation["preview"]["evidence"] = [];
  const payload = write.observation.payload;
  if (payload.kind !== "mutation") return evidence;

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
      ({ source_id, observation }) =>
        source_id === write.source_id &&
        observation.event_id === write.previousEventId,
    );
    if (previous) memory(previous, "Previous version");
    memory(write, previous ? "Updated memory" : "Initial memory");
    const start = events.find(
      ({ observation }) =>
        observation.payload.kind === "task_started" &&
        observation.run_id === write.observation.run_id &&
        observation.session_id === write.observation.session_id,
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
  const { check, subject } = request.data;
  const approval = approvals.find(
    (item) =>
      item.check.id === check.id &&
      item.check.revision === check.revision &&
      item.source_id === subject.source_id,
  );
  const recorded = run.scenario.checks.find(
    (item) =>
      item.check.id === check.id &&
      item.check.revision === check.revision &&
      item.subject.source_id === subject.source_id &&
      item.subject.event_id === subject.event_id,
  );
  const latest = events.at(-1);
  if (
    !approval ||
    !recorded ||
    !latest ||
    BigInt(latest.position) < BigInt(recorded.through)
  )
    return undefined;
  const frozen = events.filter(
    ({ position }) => BigInt(position) <= BigInt(recorded.through),
  );
  const write = frozen.find(
    ({ source_id, observation }) =>
      source_id === subject.source_id &&
      observation.event_id === subject.event_id,
  );
  if (!write) return undefined;
  const result = visible.find(({ check_id }) => check_id === recorded.check_id);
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
      id: `recorded/${check.id}/${subject.event_id}`,
      input: result?.input ?? null,
      check_id: result?.check_id ?? null,
      job_id: null,
      status: result ? "evaluated" : "pending",
    },
    review: null,
    preview: {
      subject,
      through: recorded.through,
      review_bytes: 0,
      requests: 0,
      evidence: evidenceFor(write, frozen),
      gaps,
    },
  };
}
