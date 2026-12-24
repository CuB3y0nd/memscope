import { ApprovedCheck } from "../../checks/explanation";
import { eventPreview } from "../../evidence/activity/event-title";
import { EvidenceLink } from "../../evidence/links";
import { useObservation } from "../../evidence/observation";
import { EvidenceTrail, type TrailStep } from "../../evidence/trail";
import type { Event } from "../../journal/evidence/event";
import {
  findingPath,
  type FindingDetail,
} from "../../journal/evidence/finding";
import { capturedEvent, capturedRun } from "../../journal/evidence/references";
import { Disclosure } from "../../ui/disclosure";
import { Loading, ReadError, Unknown } from "../../ui/status";
import { FindingMemoryUse } from "./memory-use";

/** Follow the checked subject and its qualified relations at the saved boundary. */
export function FindingEvidence({ detail }: { detail: FindingDetail }) {
  const { finding, current } = detail;
  const { source_id: source, event_id: id } = finding.subject;
  const observed = useObservation(source, id);
  const showUsage = current && finding.subject_kind === "mutation";
  return (
    <section
      className="finding-section"
      id="memory-trace"
      aria-label="Finding evidence"
    >
      <h2>Memory trace</h2>
      <div className="finding-trace-grid" data-usage={showUsage}>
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
        {showUsage && <FindingMemoryUse selection={findingPath(finding)} />}
      </div>
      <Disclosure className="content-field" label="What was checked">
        <div className="content-part detail-stack">
          <ApprovedCheck check={finding.check} />
          <EvidenceLink reference={{ kind: "check", id: finding.check_id }}>
            Open check result
          </EvidenceLink>
        </div>
      </Disclosure>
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
  const written = payload.kind === "mutation" && payload.change === "write";
  const extraction =
    written && observation.operation_event_id === payload.extraction_event_id
      ? observation.operation_event_id
      : undefined;
  const origin = useObservation(
    source,
    extraction ?? id,
    extraction !== undefined,
  );
  if (BigInt(observation.position) > BigInt(through)) {
    return (
      <Unknown>
        The checked observation is unavailable at the time of the check.
      </Unknown>
    );
  }
  const steps: TrailStep[] = [];
  if (written) {
    if (
      extraction &&
      origin.isSuccess &&
      BigInt(origin.data.position) <= BigInt(through)
    ) {
      steps.push({
        label: "Open source extraction",
        reference: capturedEvent(source, extraction, through),
        detail: "Recorded input to the extraction that supplied this write.",
      });
    } else if (extraction && origin.isPending) {
      steps.push({ label: "Reading the source…", state: "gap" });
    } else {
      steps.push({
        label:
          extraction && origin.isSuccess
            ? "This extraction arrived after the original check."
            : "No verified source extraction at this check",
        state: "gap",
      });
    }
  }
  if (payload.kind === "state_observed" && payload.snapshot.through_event) {
    const entry = payload.snapshot.through_event;
    steps.push({
      label: "View what the task asked",
      reference: capturedEvent(entry.source_id, entry.event_id),
    });
  }
  steps.push({
    label: written ? "Open recorded write" : "Open checked observation",
    reference: capturedEvent(source, id, through),
    state: "selected",
    detail:
      written || payload.kind === "task_result"
        ? undefined
        : eventPreview(payload),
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
