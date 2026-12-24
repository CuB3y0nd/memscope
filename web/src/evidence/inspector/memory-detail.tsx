import { Disclosure } from "../../ui/disclosure";
import { useQuery } from "@tanstack/react-query";
import { readJournal } from "../../journal/client";
import { memoryHead, type Version } from "../../journal/evidence/memory";
import { capturedEvent } from "../../journal/evidence/references";
import { Loading, ReadError, Unknown } from "../../ui/status";
import { EvidenceLink } from "../links";
import { MemoryLineage } from "./memory-lineage";

const unknownHead = {
  no_verified_baseline: "No verified current snapshot is available.",
  unordered_writes: "The native order of observed versions is unknown.",
  unverified_after_snapshot:
    "Later observations may affect the verified snapshot.",
};

/** Show historical content and distinguish separate current-state and use evidence. */
export function MemoryDetail({ version }: { version: Version }) {
  const head = useQuery({
    queryKey: ["head", version.version_id],
    queryFn: ({ signal }) =>
      readJournal(
        `memory-versions/${encodeURIComponent(version.version_id)}/head`,
        memoryHead,
        signal,
      ),
  });

  return (
    <div className="detail-stack">
      <section className="detail-stack">
        <h3>Observed version</h3>
        {version.text === null ? (
          <Unknown>Content is unavailable.</Unknown>
        ) : (
          <blockquote className="memory-wording">
            {version.text || "Empty."}
          </blockquote>
        )}
        <Disclosure className="content-field" label="Backend record details">
          <dl className="details">
            <div>
              <dt>Backend record ID</dt>
              <dd>{version.native_id}</dd>
            </div>
            <div>
              <dt>Created</dt>
              <dd>{version.native_times?.created_at ?? "Unobserved"}</dd>
            </div>
            <div>
              <dt>Modified</dt>
              <dd>{version.native_times?.updated_at ?? "Unobserved"}</dd>
            </div>
          </dl>
        </Disclosure>
      </section>
      <MemoryLineage memory={version} />
      <section aria-label="Current state">
        <h4>Current state</h4>
        {head.isPending && <Loading>Loading current state…</Loading>}
        {head.isError && <ReadError error={head.error} />}
        {head.isSuccess && (
          <>
            {head.data.status === "known_at_snapshot" ? (
              <p className="text-accent">Known at snapshot</p>
            ) : (
              <p className="text-muted">
                <strong>Unknown.</strong> {unknownHead[head.data.reason]}
              </p>
            )}
            {head.data.snapshot && (
              <div>
                <p className="text-muted">
                  Verified at {head.data.snapshot.captured_at}
                </p>
                <EvidenceLink
                  reference={capturedEvent(
                    head.data.snapshot.event.source_id,
                    head.data.snapshot.event.event_id,
                  )}
                >
                  Open verified snapshot
                </EvidenceLink>
              </div>
            )}
            {head.data.status === "unknown" && head.data.deletion && (
              <EvidenceLink
                reference={capturedEvent(
                  head.data.deletion.source_id,
                  head.data.deletion.event_id,
                )}
              >
                Open recorded deletion
              </EvidenceLink>
            )}
          </>
        )}
      </section>
    </div>
  );
}
