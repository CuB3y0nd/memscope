import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useCsrf } from "../../app/session-context";
import { readJournal } from "../../journal/client";
import {
  comparisonReference,
  type ExperimentReport,
} from "../../journal/evidence/experiment";

/** Confirmed and open concerns on the write being repaired. */
export type RepairScope = {
  hasRelatedFindings: boolean;
  current: boolean;
  concerns?: { headline: string; evidenceNeeded: string | null }[];
};

/** Submit one decision on the reviewed comparison. A lost response is never retried. */
export function RepairDecision({
  offer,
  reference,
  scope,
  stateCorrection,
  changeCount,
  recall = false,
}: {
  offer: NonNullable<ExperimentReport["repair_offer"]>;
  reference: ExperimentReport["reference"];
  scope: RepairScope;
  stateCorrection: boolean;
  changeCount: number;
  recall?: boolean;
}) {
  const csrf = useCsrf();
  const cache = useQueryClient();
  const submit = useMutation({
    mutationFn: (decision: "approve" | "decline") =>
      readJournal(
        `experiments/${reference.id}/${reference.revision}/decision`,
        comparisonReference,
        new AbortController().signal,
        { target_id: offer.target_id, decision },
        csrf,
      ),
    retry: false,
    onSettled: async () => cache.invalidateQueries({ queryKey: ["findings"] }),
  });
  const busy = submit.isPending || submit.isSuccess;
  return (
    <section
      aria-label="Repair decision"
      className="grid gap-3 rounded-md border border-rule bg-muted/5 p-4"
    >
      <div className="space-y-1">
        <h3>{recall ? "Apply this recall patch?" : "Apply to Agent Memory"}</h3>
        <p className="max-w-[68ch] text-sm text-muted">
          {recall
            ? "Replay the tested recall policy on an isolated copy, then review the repaired answer and its separate confirmation. Stored memories stay unchanged."
            : changeCount > 1
              ? `Apply all ${String(changeCount)} tested changes together on ${offer.target_label}. MemScope will recheck every edited memory and rerun both tasks.`
              : stateCorrection
                ? "Apply the verified wording to this memory. Both tasks will run again after the update."
                : "Replace this memory with the tested version, then rerun the affected task and the normal task to verify the repair."}
        </p>
        {scope.hasRelatedFindings && (
          <p className="text-sm text-muted">
            <a className="evidence-link" href="#related-findings">
              Review related findings
            </a>{" "}
            on the same write.
          </p>
        )}
      </div>
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          className="button primary"
          disabled={!csrf || busy || submit.isError}
          onClick={() => {
            submit.mutate("approve");
          }}
        >
          {recall ? "Approve and apply" : "Apply"}
        </button>
        <button
          type="button"
          className="button"
          disabled={!csrf || busy || submit.isError}
          onClick={() => {
            submit.mutate("decline");
          }}
        >
          Decline
        </button>
      </div>
      {submit.isError && (
        <p className="text-warn" role="alert">
          Could not confirm the decision. Reopen the comparison to check its
          latest status.
        </p>
      )}
    </section>
  );
}
