import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { readJournal } from "../../journal/client";
import { version, type Version } from "../../journal/evidence/memory";
import {
  capturedEvent,
  capturedMemory,
} from "../../journal/evidence/references";
import { Disclosure } from "../../ui/disclosure";
import { ReadError, Unknown } from "../../ui/status";
import { ReceiptTime } from "../activity/receipt-time";
import { EvidenceLink } from "../links";
import { MemoryChange } from "../memory-change";
import { useObservation } from "../observation";
import { EvidenceTrail, type TrailStep } from "../trail";
import { VersionLinks } from "./event/versions";

/** Show one proved version transition and the capture the selected version came from. */
export function MemoryLineage({ memory }: { memory: Version }) {
  const {
    source_id: source,
    captured_by: captureId,
    previous_version_id: prior,
  } = memory;
  const capture = useObservation(source, captureId);
  const extractionId = capture.data?.operation_event_id;
  const extraction = useObservation(
    source,
    extractionId ?? captureId,
    extractionId !== undefined,
  );
  const writes =
    extractionId && extraction.isSuccess
      ? extraction.data.operation_writes
      : undefined;
  const related =
    writes?.writes.filter((item) => item.version_id !== memory.version_id) ??
    [];
  const steps: TrailStep[] = [];
  if (prior) {
    steps.push({ label: "Previous version", reference: capturedMemory(prior) });
  }
  steps.push({
    label: "This version",
    state: "selected",
    detail: (
      <>
        {capture.data && <ReceiptTime value={capture.data.received_at} />}
        <div className="lineage-branch">
          <EvidenceLink reference={capturedEvent(source, captureId)}>
            Open capture event
          </EvidenceLink>
          {extractionId && (
            <EvidenceLink reference={capturedEvent(source, extractionId)}>
              Open source extraction
            </EvidenceLink>
          )}
        </div>
      </>
    ),
  });
  return (
    <section className="detail-stack" aria-label="Memory history">
      <h4>Memory history</h4>
      <EvidenceTrail label="Verified version history" steps={steps} />
      {!prior && (
        <p className="text-sm text-muted">No earlier version is linked.</p>
      )}
      {prior && <PriorText previous={prior} selected={memory.text} />}
      {(related.length > 0 || writes?.truncated) && (
        <Disclosure
          className="content-field"
          label="Other memories from this extraction"
        >
          <div className="content-part">
            <VersionLinks versions={related.slice(0, 4)} truncated={false} />
            {(related.length > 4 || writes?.truncated) && extractionId && (
              <EvidenceLink reference={capturedEvent(source, extractionId)}>
                See more in the source extraction
              </EvidenceLink>
            )}
          </div>
        </Disclosure>
      )}
    </section>
  );
}

function PriorText({
  previous,
  selected,
}: {
  previous: string;
  selected: string | null;
}) {
  const [open, setOpen] = useState(false);
  const prior = useQuery({
    enabled: open,
    queryKey: ["memory-history", previous],
    queryFn: ({ signal }) =>
      readJournal(
        `memory-versions/${encodeURIComponent(previous)}`,
        version,
        signal,
      ),
  });
  return (
    <Disclosure
      className="content-field"
      open={open}
      onOpenChange={setOpen}
      label="Compare version wording"
    >
      <div className="content-part">
        {prior.isError && <ReadError error={prior.error} />}
        {prior.isSuccess &&
          (prior.data.text === null || selected === null ? (
            <Unknown>
              Both recorded wordings are needed for a comparison.
            </Unknown>
          ) : (
            <MemoryChange
              before={prior.data.text}
              after={selected}
              labels={["Previous version", "This version"]}
            />
          ))}
      </div>
    </Disclosure>
  );
}
