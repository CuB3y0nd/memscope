import { eventPreview } from "../../evidence/activity/event-title";
import { LineageCanvas } from "../../evidence/inspector/lineage-canvas";
import { EvidenceLink } from "../../evidence/links";
import { useObservation } from "../../evidence/observation";
import { EvidenceTrail, type TrailStep } from "../../evidence/trail";
import type { Event } from "../../journal/evidence/event";
import {
  findingPath,
  type FindingDetail,
} from "../../journal/evidence/finding";
import {
  capturedEvent,
  capturedMemory,
  capturedRun,
} from "../../journal/evidence/references";
import { Loading, ReadError, Unknown } from "../../ui/status";
import { FindingMemoryUse } from "./memory-use";

/** Follow the checked subject and its qualified relations at the saved boundary. */
export function FindingEvidence({ detail }: { detail: FindingDetail }) {
  const { finding, current } = detail;
  const { source_id: source, event_id: id } = finding.subject;
  const observed = useObservation(source, id);

  return (
    <section
      className="finding-section"
      id="memory-trace"
      aria-labelledby="memory-trace-heading"
    >
      <h2 id="memory-trace-heading">Memory Trace</h2>
      {observed.isPending && (
        <Loading>Reading the checked observation…</Loading>
      )}
      {observed.isError && <ReadError error={observed.error} />}
      {observed.isSuccess && (
        <CheckedTrace
          observation={observed.data}
          through={finding.through}
          selection={current ? findingPath(finding) : undefined}
        />
      )}
    </section>
  );
}

function CheckedTrace({
  observation,
  through,
  selection,
}: {
  observation: Event;
  through: string;
  selection: string | undefined;
}) {
  if (BigInt(observation.position) > BigInt(through)) {
    return (
      <Unknown>
        The checked observation is unavailable at the time of the check.
      </Unknown>
    );
  }
  const { payload } = observation.observation;
  if (payload.kind === "mutation" && payload.change === "write") {
    return (
      <WriteTrace
        observation={observation}
        extraction={
          observation.operation_event_id === payload.extraction_event_id
            ? observation.operation_event_id
            : undefined
        }
        through={through}
        selection={selection}
      />
    );
  }

  const {
    source_id: source,
    observation: { event_id: id, run_id: run },
  } = observation;
  const steps: TrailStep[] = [];
  if (payload.kind === "state_observed" && payload.snapshot.through_event) {
    const entry = payload.snapshot.through_event;
    steps.push({
      label: "View what the task asked",
      reference: capturedEvent(entry.source_id, entry.event_id),
    });
  }
  steps.push({
    label: "Open checked observation",
    reference: capturedEvent(source, id, through),
    state: "selected",
    detail: payload.kind === "task_result" ? undefined : eventPreview(payload),
  });
  if (
    run &&
    (payload.kind === "task_started" ||
      payload.kind === "task_result" ||
      payload.kind === "context_use")
  ) {
    steps.push({
      label: "Follow the task, recall and model input",
      reference: capturedRun(source, run, through),
    });
  }
  return <EvidenceTrail label="Source and checked observation" steps={steps} />;
}

function WriteTrace({
  observation,
  extraction,
  through,
  selection,
}: {
  observation: Event;
  extraction: string | undefined;
  through: string;
  selection: string | undefined;
}) {
  const {
    source_id: source,
    observation: { event_id: id },
  } = observation;
  const origin = useObservation(
    source,
    extraction ?? id,
    extraction !== undefined,
  );
  const verified =
    extraction &&
    origin.isSuccess &&
    BigInt(origin.data.position) <= BigInt(through);

  return (
    <LineageCanvas>
      <div className="finding-write-trace">
        <section
          className="lineage-node"
          data-node={verified ? "checked-source" : undefined}
          data-kind={verified ? "extraction" : "gap"}
        >
          <h3>Source Conversation</h3>
          {verified ? (
            <EvidenceLink
              reference={capturedEvent(source, extraction, through)}
            >
              View Conversation
            </EvidenceLink>
          ) : extraction && origin.isPending ? (
            <Loading>Reading the source…</Loading>
          ) : (
            <p className="text-muted">
              {extraction && origin.isSuccess
                ? "This extraction arrived after the original check."
                : "No verified source extraction at this check"}
            </p>
          )}
        </section>
        <section
          className="lineage-node"
          data-node="checked-write"
          data-kind="selected"
          data-from-extraction={verified ? "checked-source" : undefined}
        >
          <h3>Flagged Memory Write</h3>
          <EvidenceLink reference={capturedEvent(source, id, through)}>
            Open recorded write
          </EvidenceLink>
          {selection && observation.observed_version_id && (
            <EvidenceLink
              reference={capturedMemory(observation.observed_version_id)}
            >
              Lineage Graph
            </EvidenceLink>
          )}
        </section>
        {selection && <FindingMemoryUse selection={selection} />}
      </div>
    </LineageCanvas>
  );
}
