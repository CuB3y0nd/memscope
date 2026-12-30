import { EvidenceLink } from "../../evidence/links";
import { MemoryChange } from "../../evidence/memory-change";
import type { ExperimentReport } from "../../journal/evidence/experiment";
import { capturedEvent } from "../../journal/evidence/references";

type VerifiedRecovery = NonNullable<ExperimentReport["recovery"]>;

/** Display the exact patch together whether it passed or stopped. */
export function TestedMemoryChanges({
  evidence,
}: {
  evidence: VerifiedRecovery;
}) {
  const {
    original_memory,
    replacement_memory,
    edits,
    related_changes = [],
  } = evidence;
  return (
    <div className="grid min-w-0 gap-4">
      {original_memory !== replacement_memory && (
        <MemoryChange
          before={original_memory}
          after={replacement_memory}
          {...(edits ? { edits } : {})}
        />
      )}
      {related_changes.map((change) => (
        <div
          key={JSON.stringify(change.subject)}
          className="grid min-w-0 gap-2"
        >
          <EvidenceLink
            reference={capturedEvent(
              change.subject.source_id,
              change.subject.event_id,
            )}
          >
            Open Related Memory Write
          </EvidenceLink>
          <MemoryChange
            before={change.original_memory}
            after={change.replacement_memory}
          />
        </div>
      ))}
    </div>
  );
}
