import { skipToken, useQuery } from "@tanstack/react-query";
import { FileText, GitCommitHorizontal } from "lucide-react";
import type { ReactNode } from "react";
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
import { MemoryChange } from "../memory-change";
import { useObservation } from "../observation";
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
}: {
  memory: Version;
  title: string;
}) {
  const capture = useObservation(memory.source_id, memory.captured_by);
  const session = capture.data?.observation.session_id;
  return (
    <li className="revision-step">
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
  return (
    <section className="detail-stack" aria-label="Memory history">
      <h3>Memory History</h3>
      <div className="lineage-map">
        <ol
          className="revision-list"
          aria-label="Verified version history"
          role="list"
        >
          {earlier.isSuccess && (
            <EarlierRevision memory={earlier.data} title="Earlier version" />
          )}
          {previous.isSuccess && (
            <EarlierRevision memory={previous.data} title="Previous version" />
          )}
          {prior && previous.isError && (
            <li className="revision-step">
              <GitCommitHorizontal size={16} aria-hidden="true" />
              <div>
                <EvidenceLink reference={capturedMemory(prior)}>
                  Previous version
                </EvidenceLink>
                <ReadError error={previous.error} />
              </div>
            </li>
          )}
          <li className="revision-step" data-current="true">
            <GitCommitHorizontal size={16} aria-hidden="true" />
            <div className="revision-current">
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
              {typeof predecessorText === "string" &&
              memory.text !== null &&
              predecessorText !== memory.text ? (
                <MemoryChange
                  before={predecessorText}
                  after={memory.text}
                  labels={["Before this write", "After this write"]}
                />
              ) : (
                <StoredMemory text={memory.text} />
              )}
              {extractionId ? (
                <div className="revision-source">
                  <FileText size={15} aria-hidden="true" />
                  <div>
                    <EvidenceLink
                      reference={capturedEvent(source, extractionId)}
                    >
                      Open source extraction
                    </EvidenceLink>
                    {input?.status === "available" && input.text && (
                      <p className="line-clamp-2 wrap-anywhere">{input.text}</p>
                    )}
                    {related.length > 0 && (
                      <div className="lineage-siblings">
                        <span>Also written</span>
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
                      </div>
                    )}
                  </div>
                </div>
              ) : recordedCapture?.payload.kind === "mutation" ? (
                <p className="text-xs text-muted">Extraction not verified</p>
              ) : null}
              {!write && (
                <EvidenceLink reference={capturedEvent(source, captureId)}>
                  Open capture event
                </EvidenceLink>
              )}
            </div>
          </li>
        </ol>
        <RecordedUses id={memory.version_id} />
      </div>
    </section>
  );
}
