import { skipToken, useQuery } from "@tanstack/react-query";
import { FileText, GitCommitHorizontal, GitFork, Layers2 } from "lucide-react";
import { useRef, type ReactNode } from "react";
import { readJournal } from "../../journal/client";
import type { Event } from "../../journal/evidence/event";
import { version, type Version } from "../../journal/evidence/memory";
import {
  capturedEvent,
  capturedMemory,
} from "../../journal/evidence/references";
import { ReadError, Unknown } from "../../ui/status";
import { ReceiptTime } from "../activity/receipt-time";
import { EvidenceLink } from "../links";
import { MemoryChange, MemoryDelta } from "../memory-change";
import { useObservation } from "../observation";
import { LineageBranch } from "./lineage-branch";
import { LineageNavigator } from "./lineage-navigator";
import { RecordState } from "./record-state";
import { RecordedUses } from "./memory-uses";

function useVersion(id: string | undefined) {
  return useQuery({
    queryKey: ["memory-history", id],
    queryFn:
      id === undefined
        ? skipToken
        : ({ signal }) =>
            readJournal(
              `memory-versions/${encodeURIComponent(id)}`,
              version,
              signal,
            ),
  });
}

/** Display the observed text without interpreting it as markup. */
export function StoredMemory({ text }: { text: string | null }) {
  return text === null ? (
    <Unknown>Content is unavailable.</Unknown>
  ) : (
    <blockquote className="memory-wording">{text || "Empty."}</blockquote>
  );
}

/** Keep the original write legible when the follow-up version read fails. */
export function WriteLineage({
  write,
  text,
  findings,
}: {
  write: Event;
  text: string | null;
  findings: ReactNode;
}) {
  const observed = useVersion(write.observed_version_id);
  return (
    <section className="detail-stack" aria-label="Memory write evidence">
      {observed.isSuccess ? (
        <MemoryLineage
          memory={observed.data}
          write={write}
          findings={findings}
        />
      ) : (
        <>
          <StoredMemory text={text} />
          {findings}
          {observed.isError && <ReadError error={observed.error} />}
        </>
      )}
    </section>
  );
}

function EarlierRevision({
  memory,
  title,
  from,
}: {
  memory: Version;
  title: string;
  from?: string | undefined;
}) {
  const capture = useObservation(memory.source_id, memory.captured_by);
  const session = capture.data?.observation.session_id;
  return (
    <li
      className="lineage-node revision-step"
      data-node={memory.version_id}
      data-kind="revision"
      data-from-revision={from}
    >
      <GitCommitHorizontal size={16} aria-hidden="true" />
      <div>
        <div className="revision-meta">
          <EvidenceLink reference={capturedMemory(memory.version_id)}>
            {title}
          </EvidenceLink>
          {session && <span title={session}>{session}</span>}
          {capture.data && (
            <ReceiptTime value={capture.data.received_at} compact />
          )}
        </div>
        {memory.text !== null && (
          <p className="line-clamp-2 wrap-anywhere">{memory.text}</p>
        )}
      </div>
    </li>
  );
}

/** Follow verified predecessors and show what each linked task actually received. */
export function MemoryLineage({
  memory,
  write,
  findings,
}: {
  memory: Version;
  write?: Event;
  findings?: ReactNode;
}) {
  const comparison = useRef<HTMLDivElement>(null);
  const {
    source_id: source,
    captured_by: captureId,
    previous_version_id: prior,
  } = memory;
  const capture = useObservation(source, captureId, !write);
  const capturedBy = write ?? capture.data;
  const extractionId = capturedBy?.operation_event_id;
  const extraction = useObservation(
    source,
    extractionId ?? captureId,
    extractionId !== undefined,
  );
  const extract = extraction.data?.observation.payload;
  const input =
    extract?.kind === "operation" && extract.name === "extract"
      ? extract.inputs.new_messages
      : undefined;
  const writes = extraction.data?.operation_writes;
  const related =
    writes?.writes.filter((item) => item.version_id !== memory.version_id) ??
    [];
  const previous = useVersion(prior);
  const earlier = useVersion(previous.data?.previous_version_id);
  const predecessorText = previous.data?.text;
  const recordedCapture = capturedBy?.observation;
  const wordingChange =
    typeof predecessorText === "string" &&
    memory.text !== null &&
    predecessorText !== memory.text
      ? { before: predecessorText, after: memory.text }
      : undefined;
  return (
    <section className="detail-stack" aria-label="Lineage Graph">
      <LineageNavigator>
        <ol
          className="revision-grid"
          aria-label="Verified version history"
          role="list"
        >
          {earlier.isSuccess && (
            <EarlierRevision memory={earlier.data} title="Earlier version" />
          )}
          {previous.isSuccess && (
            <EarlierRevision
              memory={previous.data}
              title="Previous version"
              from={earlier.data?.version_id}
            />
          )}
          {prior && previous.isError && (
            <li
              className="lineage-node revision-step"
              data-node={prior}
              data-kind="revision"
            >
              <GitCommitHorizontal size={16} aria-hidden="true" />
              <div>
                <EvidenceLink reference={capturedMemory(prior)}>
                  Previous version
                </EvidenceLink>
                <ReadError error={previous.error} />
              </div>
            </li>
          )}
          {extractionId && (
            <li
              className="lineage-node revision-extraction"
              data-node="extraction"
              data-kind="extraction"
              data-lineage-branch=""
            >
              <div className="lineage-label">
                <FileText size={14} aria-hidden="true" /> Extraction
              </div>
              <EvidenceLink reference={capturedEvent(source, extractionId)}>
                Open source extraction
              </EvidenceLink>
              <LineageBranch
                target={{
                  kind: "extraction",
                  source,
                  event: extractionId,
                  version: memory.version_id,
                }}
                label="Explore extraction"
              />

              {input?.status === "available" && input.text && (
                <p className="line-clamp-2 wrap-anywhere">{input.text}</p>
              )}
            </li>
          )}
          <li
            className="lineage-node revision-selected"
            data-kind="selected"
            data-node="selected"
            data-from-revision={prior}
            data-from-extraction={extractionId ? "extraction" : undefined}
            data-wide={related.length === 0}
          >
            <div className="lineage-label">
              <Layers2 size={14} aria-hidden="true" />{" "}
              {prior ? "Verified update" : "Recorded version"}
            </div>
            <div className="revision-meta">
              {write ? (
                <EvidenceLink reference={capturedMemory(memory.version_id)}>
                  Written version
                </EvidenceLink>
              ) : (
                <h4>Observed version</h4>
              )}
              {recordedCapture?.session_id && (
                <span title={recordedCapture.session_id}>
                  {recordedCapture.session_id}
                </span>
              )}
            </div>
            {findings}
            {wordingChange && <MemoryDelta {...wordingChange} />}
            {wordingChange && (
              <button
                type="button"
                className="button quiet lineage-compare"
                onClick={() => {
                  comparison.current?.focus({ preventScroll: true });
                  comparison.current?.scrollIntoView({ block: "start" });
                }}
              >
                Compare wording
              </button>
            )}
            {!extractionId && recordedCapture?.payload.kind === "mutation" && (
              <p className="lineage-node-note">Extraction not verified</p>
            )}
            {!write && (
              <EvidenceLink reference={capturedEvent(source, captureId)}>
                Open capture event
              </EvidenceLink>
            )}
          </li>
          {related.length > 0 && (
            <li
              className="lineage-node revision-siblings"
              data-kind="extraction"
              data-node="siblings"
              data-from-extraction="extraction"
            >
              <div className="lineage-label">
                <GitFork size={14} aria-hidden="true" /> Also written
              </div>
              {related.slice(0, 2).map((item) => (
                <EvidenceLink
                  key={item.version_id}
                  reference={capturedMemory(item.version_id)}
                >
                  <span className="line-clamp-2 wrap-anywhere">
                    {item.text ?? "Memory content unavailable"}
                  </span>
                </EvidenceLink>
              ))}
            </li>
          )}
        </ol>
        <RecordedUses id={memory.version_id} />
        <RecordState version={memory} compact={Boolean(write)} />
      </LineageNavigator>
      {wordingChange ? (
        <div ref={comparison} tabIndex={-1} className="lineage-comparison">
          <MemoryChange
            {...wordingChange}
            labels={["Before this write", "After this write"]}
          />
        </div>
      ) : (
        <StoredMemory text={memory.text} />
      )}
    </section>
  );
}
