import { skipToken, useQuery } from "@tanstack/react-query";
import { FileText, GitCommitHorizontal, GitFork, Layers2 } from "lucide-react";
import { useRef, type ReactNode } from "react";
import { readJournal } from "../../journal/client";
import type { Event } from "../../journal/evidence/event";
import { findingPath } from "../../journal/evidence/finding";
import {
  version,
  versionLineage,
  type LineageCapture,
  type Version,
} from "../../journal/evidence/memory";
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
import { WithdrawalNodes } from "./lineage-withdrawal";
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

function LinkedRevision({
  capture,
  title,
  anchor,
}: {
  capture: LineageCapture;
  title: string;
  anchor: string;
}) {
  return (
    <li
      className="lineage-node revision-step"
      data-node={capture.version_id}
      data-kind="revision"
      data-from-revision={
        capture.previous_version_id === anchor
          ? "selected"
          : capture.previous_version_id
      }
    >
      <GitCommitHorizontal size={16} aria-hidden="true" />
      <div className="revision-meta">
        <EvidenceLink reference={capturedMemory(capture.version_id)}>
          {title}
        </EvidenceLink>
        {capture.session_id && (
          <span title={capture.session_id}>{capture.session_id}</span>
        )}
        <ReceiptTime value={capture.received_at} compact />
      </div>
      {capture.unverified_predecessor && (
        <p className="lineage-node-note">Earlier link could not be verified.</p>
      )}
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
  const { source_id: source, captured_by: captureId } = memory;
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
  const lineage = useQuery({
    queryKey: ["memory-lineage", memory.version_id],
    queryFn: ({ signal }) =>
      readJournal(
        `memory-versions/${encodeURIComponent(memory.version_id)}/lineage`,
        versionLineage,
        signal,
      ),
  });
  const captures = lineage.data?.versions ?? [];
  const changes = lineage.data?.changes ?? [];
  const incoming = changes.filter(
    ({ replacement }) => replacement.version_id === memory.version_id,
  );
  const outgoing = changes.filter(
    ({ earlier }) => earlier.version_id === memory.version_id,
  );
  const selectedIndex = captures.findIndex(
    (capture) => capture.version_id === memory.version_id,
  );
  const selected = captures[selectedIndex];
  const firstNearby = Math.max(0, selectedIndex - 2);
  const lastNearby = selectedIndex + 3;
  const hasOuterLinks =
    lineage.data?.limited ||
    (selectedIndex >= 0 && (firstNearby > 0 || lastNearby < captures.length));
  const prior = selected?.previous_version_id ?? undefined;
  const previous = useVersion(prior);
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
          {captures
            .slice(firstNearby, Math.max(0, selectedIndex))
            .map((capture) => (
              <LinkedRevision
                key={capture.version_id}
                capture={capture}
                title={
                  capture.version_id === prior
                    ? "Previous version"
                    : "Earlier version"
                }
                anchor={memory.version_id}
              />
            ))}
          {extractionId && (
            <li
              className="lineage-node"
              data-node="extraction"
              data-kind="extraction"
            >
              <div className="lineage-node-head">
                <div className="lineage-label">
                  <FileText size={14} aria-hidden="true" />
                  <EvidenceLink reference={capturedEvent(source, extractionId)}>
                    Open source extraction
                  </EvidenceLink>
                </div>
                <LineageBranch
                  target={{
                    kind: "extraction",
                    source,
                    event: extractionId,
                    version: memory.version_id,
                  }}
                  label="Explore extraction"
                />
              </div>
              {input?.status === "available" && input.text && (
                <p className="line-clamp-2 wrap-anywhere">{input.text}</p>
              )}
            </li>
          )}
          {incoming.map((change) => (
            <WithdrawalNodes
              key={findingPath(change.finding)}
              change={change}
              anchor={memory.version_id}
            />
          ))}
          <li
            className="lineage-node revision-selected"
            data-kind="selected"
            data-node="selected"
            data-from-revision={prior}
            data-from-extraction={extractionId ? "extraction" : undefined}
          >
            <div className="revision-meta">
              <div className="lineage-label">
                <Layers2 size={14} aria-hidden="true" />
                {write ? (
                  <EvidenceLink reference={capturedMemory(memory.version_id)}>
                    Written version
                  </EvidenceLink>
                ) : (
                  <h4>Observed version</h4>
                )}
              </div>
              {prior && (
                <span className="lineage-verified-version">
                  Verified update
                </span>
              )}
              {recordedCapture?.session_id && (
                <span title={recordedCapture.session_id}>
                  {recordedCapture.session_id}
                </span>
              )}
            </div>
            {findings}
            {selected?.unverified_predecessor && (
              <p className="lineage-node-note">
                Earlier link could not be verified.
              </p>
            )}
            {previous.isError && <ReadError error={previous.error} />}
            {wordingChange ? (
              <MemoryDelta {...wordingChange} />
            ) : (
              <StoredMemory text={memory.text} />
            )}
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
            {!extractionId &&
              changes.length === 0 &&
              recordedCapture?.payload.kind === "mutation" && (
                <p className="lineage-node-note">Extraction not verified</p>
              )}
            {!write && (
              <EvidenceLink reference={capturedEvent(source, captureId)}>
                Open capture event
              </EvidenceLink>
            )}
          </li>
          {outgoing.map((change) => (
            <WithdrawalNodes
              key={findingPath(change.finding)}
              change={change}
              anchor={memory.version_id}
            />
          ))}
          {related.length > 0 && (
            <li
              className="lineage-node"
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
          {selectedIndex >= 0 &&
            captures
              .slice(selectedIndex + 1, lastNearby)
              .map((capture, index) => (
                <LinkedRevision
                  key={capture.version_id}
                  capture={capture}
                  title={index === 0 ? "Next version" : "Later version"}
                  anchor={memory.version_id}
                />
              ))}
        </ol>
        {lineage.isError && <ReadError error={lineage.error} />}
        {hasOuterLinks && (
          <p className="lineage-node-note">
            More links are available from connected memories.
          </p>
        )}
        <RecordedUses key={memory.version_id} id={memory.version_id} />
        <RecordState version={memory} compact={Boolean(write)} />
      </LineageNavigator>
      {wordingChange && (
        <div ref={comparison} tabIndex={-1} className="lineage-comparison">
          <MemoryChange
            {...wordingChange}
            labels={["Before this write", "After this write"]}
          />
        </div>
      )}
    </section>
  );
}
