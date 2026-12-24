import { useQuery } from "@tanstack/react-query";
import { linkVertical } from "d3-shape";
import {
  ArrowDown,
  ArrowUpRight,
  FileOutput,
  GitCommitHorizontal,
  Layers2,
} from "lucide-react";
import { useState } from "react";
import { readJournal } from "../../journal/client";
import { version, type Version } from "../../journal/evidence/memory";
import {
  capturedEvent,
  capturedMemory,
  type EvidenceReference,
} from "../../journal/evidence/references";
import { Disclosure } from "../../ui/disclosure";
import { ReadError, Unknown } from "../../ui/status";
import { ReceiptTime } from "../activity/receipt-time";
import { EvidenceLink } from "../links";
import { MemoryChange } from "../memory-change";
import { useObservation } from "../observation";
import { VersionLinks } from "./event/versions";
import { RecordedUses } from "./memory-uses";

const join = linkVertical();

function TraceNode({
  title,
  relation,
  reference,
  icon: Icon,
}: {
  title: string;
  relation: string;
  reference: EvidenceReference;
  icon: typeof Layers2;
}) {
  return (
    <div className="lineage-card">
      <EvidenceLink
        reference={reference}
        row={{ label: title, description: relation }}
      >
        <Icon size={16} aria-hidden="true" />
        <span>
          <strong>{title}</strong>
          <small>{relation}</small>
        </span>
        <ArrowUpRight className="lineage-open" size={13} aria-hidden="true" />
      </EvidenceLink>
    </div>
  );
}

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
  const captured = capture.data?.observation.payload;
  const unlinkedWrite =
    captured?.kind === "mutation" &&
    captured.change === "write" &&
    !extractionId;
  return (
    <section className="detail-stack" aria-label="Memory history">
      <h4>Memory history</h4>
      <div className="lineage-map">
        <ol
          className="lineage-flow"
          aria-label="Verified version history"
          role="list"
        >
          <li className="lineage-inputs" data-branch={prior !== undefined}>
            <div className="lineage-origin">
              {extractionId && (
                <>
                  <TraceNode
                    title="Open source extraction"
                    relation="Supplied the write"
                    reference={capturedEvent(source, extractionId)}
                    icon={FileOutput}
                  />
                  <ArrowDown
                    className="lineage-direction"
                    size={14}
                    aria-hidden="true"
                  />
                </>
              )}
              {unlinkedWrite && (
                <p className="lineage-gap">Extraction not verified</p>
              )}
              <TraceNode
                title="Open capture event"
                relation="Recorded this version"
                reference={capturedEvent(source, captureId)}
                icon={GitCommitHorizontal}
              />
            </div>
            {prior && (
              <TraceNode
                title="Previous version"
                relation="Verified predecessor"
                reference={capturedMemory(prior)}
                icon={Layers2}
              />
            )}
          </li>
          <li>
            <svg
              className="lineage-join"
              viewBox="0 0 100 24"
              preserveAspectRatio="none"
              aria-hidden="true"
            >
              {(prior ? [25, 75] : [50]).map((x) => (
                <path
                  key={x}
                  d={join({ source: [x, 0], target: [50, 24] }) ?? undefined}
                  vectorEffect="non-scaling-stroke"
                />
              ))}
            </svg>
            <div className="lineage-current" aria-current="true">
              <Layers2 size={16} aria-hidden="true" />
              <div>
                <strong>This version</strong>
                {capture.data && (
                  <ReceiptTime value={capture.data.received_at} />
                )}
              </div>
            </div>
          </li>
        </ol>
        <RecordedUses id={memory.version_id} />
      </div>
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
