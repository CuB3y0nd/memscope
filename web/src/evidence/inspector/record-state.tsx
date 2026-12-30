import { useQuery } from "@tanstack/react-query";
import { readJournal } from "../../journal/client";
import { memoryHead, type Version } from "../../journal/evidence/memory";
import { capturedEvent } from "../../journal/evidence/references";
import { Loading, ReadError } from "../../ui/status";
import { EvidenceLink } from "../links";

const unknownHead = {
  no_verified_baseline: "No verified snapshot is available.",
  unordered_writes: "The native order of observed versions is unknown.",
  unverified_after_snapshot:
    "Later observations may affect the verified snapshot.",
};

/** Display separately verified evidence about the same native record. */
export function RecordState({
  version,
  compact,
}: {
  version: Version;
  compact: boolean;
}) {
  const head = useQuery({
    queryKey: ["head", version.version_id],
    queryFn: ({ signal }) =>
      readJournal(
        `memory-versions/${encodeURIComponent(version.version_id)}/head`,
        memoryHead,
        signal,
      ),
  });

  const related =
    head.isSuccess &&
    Boolean(
      head.data.snapshot ||
      (head.data.status === "unknown" && head.data.deletion),
    );
  if (
    !related &&
    (compact ||
      (head.isSuccess &&
        head.data.status === "unknown" &&
        head.data.reason === "no_verified_baseline"))
  )
    return null;
  return (
    <section
      className="lineage-record-state"
      aria-label="Current state"
      data-node={related ? "record-state" : undefined}
      data-from-state={related ? "selected" : undefined}
    >
      <h4>Current state</h4>
      {related && <p className="text-muted">Same record</p>}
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
  );
}
