import { useQuery } from "@tanstack/react-query";
import { EvidenceLink } from "../../evidence/links";
import { readJournal } from "../../journal/client";
import { findingMemoryUse } from "../../journal/evidence/finding";
import { capturedEvent } from "../../journal/evidence/references";
import { Loading, ReadError } from "../../ui/status";

/** Show the exact submitted request when this Finding has a verified use. */
export function FindingMemoryUse({ selection }: { selection: string }) {
  const memoryUse = useQuery({
    queryKey: ["findings", selection, "memory-use"],
    queryFn: ({ signal }) =>
      readJournal(`findings/${selection}/memory-use`, findingMemoryUse, signal),
  });
  if (memoryUse.isPending)
    return <Loading>Reading verified memory use…</Loading>;
  if (memoryUse.isError) return <ReadError error={memoryUse.error} />;

  return (
    <section className="detail-stack" aria-labelledby="finding-memory-use">
      <h3 id="finding-memory-use">Use in a model request</h3>
      {memoryUse.data ? (
        <>
          <p>This memory version was sent to a model.</p>
          <EvidenceLink
            reference={capturedEvent(
              memoryUse.data.context.source_id,
              memoryUse.data.context.event_id,
              memoryUse.data.through,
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
