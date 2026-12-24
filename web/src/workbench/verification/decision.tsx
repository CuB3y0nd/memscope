import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useCsrf } from "../../app/session-context";
import { readJournal } from "../../journal/client";
import {
  comparisonReference,
  type ExperimentReport,
} from "../../journal/evidence/experiment";

/** Submit one decision on the reviewed comparison. A lost response is never retried. */
export function RepairDecision({
  id,
  offer,
  reference,
}: {
  id: string;
  offer: NonNullable<ExperimentReport["repair_offer"]>;
  reference: ExperimentReport["reference"];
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
      id={id}
      tabIndex={-1}
      aria-label="Repair decision"
      className="grid gap-3 rounded-md border border-rule bg-muted/5 p-4"
    >
      <div className="space-y-1">
        <h3>Apply this change?</h3>
        <p className="wrap-anywhere font-medium">{offer.target_label}</p>
        <p className="text-sm text-muted">
          Applies once to the stopped instance if the memory still matches. Both
          tasks run again after the edit.
        </p>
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
          Approve and apply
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
