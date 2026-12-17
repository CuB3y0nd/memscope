import { useQuery } from "@tanstack/react-query";
import { eventTitle } from "../../evidence/event-title";
import { RecordedText } from "../../evidence/inspector/content";
import { TaskInput } from "../../evidence/inspector/task-input";
import { EvidenceLink } from "../../evidence/links";
import { SnapshotRecords } from "../../evidence/snapshot-records";
import { readJournal } from "../../journal/client";
import { journalEvent, type Event } from "../../journal/evidence/event";
import type { FindingDetail } from "../../journal/evidence/finding";
import { capturedEvent, capturedRun } from "../../journal/evidence/references";
import { Loading, ReadError, Unknown } from "../../ui/status";

function useFindingObservation(source: string, id: string) {
  return useQuery({
    queryKey: ["finding-observation", source, id],
    queryFn: ({ signal }) =>
      readJournal(
        `events/${encodeURIComponent(source)}/${encodeURIComponent(id)}`,
        journalEvent,
        signal,
      ),
  });
}

/** Present the observation used by the check and the authorized relations it carries. */
export function FindingEvidence({ detail }: { detail: FindingDetail }) {
  const { finding } = detail;
  const { source_id: source, event_id: id } = finding.subject;
  const observed = useFindingObservation(source, id);
  return (
    <section
      className="surface investigation-panel"
      aria-label="Finding evidence"
    >
      <div>
        <h2 className="text-xl font-semibold">Evidence for this finding</h2>
        <p className="text-muted">
          The observation used in the original check.
        </p>
      </div>
      {observed.isPending && (
        <Loading>Reading the checked observation…</Loading>
      )}
      {observed.isError && <ReadError error={observed.error} />}
      {observed.isSuccess && (
        <ObservationTrace
          observation={observed.data}
          through={finding.through}
        />
      )}
      <EvidenceLink reference={{ kind: "check", id: finding.check_id }}>
        View rule and verdict
      </EvidenceLink>
    </section>
  );
}

function ObservationTrace({
  observation,
  through,
}: {
  observation: Event;
  through: string;
}) {
  const {
    source_id: source,
    observation: { payload, event_id: id, run_id: run },
  } = observation;
  const taskEntry =
    payload.kind === "state_observed" ? payload.snapshot.through_event : null;
  const execution =
    payload.kind === "task_started" ||
    payload.kind === "task_result" ||
    payload.kind === "context_use";
  const write = payload.kind === "mutation" && payload.change === "write";
  const original =
    write && observation.operation_event_id === payload.extraction_event_id
      ? observation.operation_event_id
      : undefined;
  return (
    <ol className="investigation-trace">
      <li className="detail-stack">
        <h3>{eventTitle(payload)}</h3>
        <ObservationSummary event={observation} />
        <EvidenceLink reference={capturedEvent(source, id, through)}>
          Open checked observation
        </EvidenceLink>
      </li>
      {write && (
        <li className="detail-stack">
          <h3>Original extraction</h3>
          {original ? (
            <OriginalExtraction
              source={source}
              id={original}
              through={through}
            />
          ) : (
            <Unknown>
              The Journal could not verify a direct extraction for this write.
            </Unknown>
          )}
        </li>
      )}
      {taskEntry && (
        <li className="detail-stack">
          <h3>Task at the snapshot boundary</h3>
          <EvidenceLink
            reference={capturedEvent(taskEntry.source_id, taskEntry.event_id)}
          >
            View what the task asked
          </EvidenceLink>
        </li>
      )}
      {execution && run && (
        <li className="detail-stack">
          <h3>Related task trace</h3>
          <EvidenceLink reference={capturedRun(source, run, through)}>
            Follow the task, recall and model input
          </EvidenceLink>
        </li>
      )}
    </ol>
  );
}

function OriginalExtraction({
  source,
  id,
  through,
}: {
  source: string;
  id: string;
  through: string;
}) {
  const extraction = useFindingObservation(source, id);
  if (extraction.isPending) return <Loading>Reading the extraction…</Loading>;
  if (extraction.isError) return <ReadError error={extraction.error} />;
  if (BigInt(extraction.data.position) > BigInt(through)) {
    return <Unknown>This extraction arrived after the original check.</Unknown>;
  }
  return (
    <EvidenceLink reference={capturedEvent(source, id, through)}>
      Open original extraction
    </EvidenceLink>
  );
}

function ObservationSummary({ event }: { event: Event }) {
  const { payload } = event.observation;
  switch (payload.kind) {
    case "mutation":
      return payload.change === "write" ? (
        <RecordedText text={payload.text} />
      ) : null;
    case "task_result":
      return (
        <RecordedText
          text={
            typeof payload.output === "string"
              ? payload.output
              : payload.output === null
                ? null
                : JSON.stringify(payload.output, null, 2)
          }
        />
      );
    case "retrieval":
      return (
        <>
          <p>
            Search query <q>{payload.query}</q>
          </p>
          <p>{payload.hits.length} memories returned by the backend.</p>
        </>
      );
    case "context_use":
      return (
        <p>
          {payload.memories.length} recorded memory fragments in this model
          request.
        </p>
      );
    case "task_started":
      return <TaskInput value={payload.input} />;
    case "state_observed": {
      if (payload.members === undefined)
        return <RecordedText text={payload.text} />;
      return (
        <>
          <p>{payload.members.length} recorded memories in this snapshot.</p>
          <SnapshotRecords source={event.source_id} members={payload.members} />
        </>
      );
    }
    default:
      return null;
  }
}
