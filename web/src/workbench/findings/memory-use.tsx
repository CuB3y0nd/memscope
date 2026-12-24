import { useQuery } from "@tanstack/react-query";
import { EvidenceLink } from "../../evidence/links";
import { readJournal } from "../../journal/client";
import { findingMemoryUse } from "../../journal/evidence/finding";
import { capturedEvent } from "../../journal/evidence/references";
import { Loading, ReadError } from "../../ui/status";

/** Link the flagged write to its exact model request when the Finding has a verified use. */
export function FindingMemoryUse({ selection }: { selection: string }) {
  const memoryUse = useQuery({
    queryKey: ["findings", selection, "memory-use"],
    queryFn: ({ signal }) =>
      readJournal(`findings/${selection}/memory-use`, findingMemoryUse, signal),
  });
  const use = memoryUse.data;
  return (
    <section
      className="lineage-node"
      aria-labelledby="finding-memory-use"
      data-node={use ? "verified-use" : undefined}
      data-kind={use ? "use" : "gap"}
      data-from-use={use ? "checked-write" : undefined}
    >
      <h3 id="finding-memory-use">Use in a model request</h3>
      {memoryUse.isPending ? (
        <Loading>Reading verified memory use…</Loading>
      ) : memoryUse.isError ? (
        <ReadError error={memoryUse.error} />
      ) : use ? (
        <>
          <p>This memory version was sent to a model.</p>
          <EvidenceLink
            reference={capturedEvent(
              use.context.source_id,
              use.context.event_id,
              use.through,
            )}
          >
            Open model request
          </EvidenceLink>
        </>
      ) : (
        <p className="text-muted">
          No model request in the original recording has been linked to this
          exact version.
        </p>
      )}
    </section>
  );
}
