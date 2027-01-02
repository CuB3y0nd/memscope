import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useCsrf } from "../../app/session-context";
import { readJournal } from "../../journal/client";
import {
  contextRepairList,
  type ContextRepair,
  type ContextRepairList,
} from "../../journal/evidence/context-repair";
import { RecordedMarkdown } from "../../evidence/markdown";
import { Loading, ReadError, Unknown } from "../../ui/status";

const stateLabels: Record<ContextRepair["state"], string> = {
  awaiting_decision: "Approval required",
  approved: "Approved, waiting to apply",
  declined: "Change declined",
  running: "Applying recall patch",
  complete: "Repair verified",
  failed: "Repair failed",
};

function RecallPatch({ experiment }: { experiment: ContextRepair }) {
  const before = experiment.original_recall;
  const after = experiment.repair_recall;
  return (
    <section aria-label="Recall patch" className="comparison-limit">
      <h3>Recall Patch</h3>
      <p className="wrap-anywhere">
        <code>
          top_k = {before.top_k}, limit = {before.limit}
        </code>{" "}
        →{" "}
        <strong>
          <code>
            top_k = {after.top_k}, limit = {after.limit}
          </code>
        </strong>
      </p>
      <p className="text-muted">
        Applied once to an isolated copy of the original checkpoint. Stored
        memories stay unchanged.
      </p>
    </section>
  );
}

function RepairDecision({
  experiment,
  selection,
}: {
  experiment: ContextRepair;
  selection: string;
}) {
  const csrf = useCsrf();
  const cache = useQueryClient();
  const path = `findings/${selection}/context-repairs/decision`;
  const submit = useMutation({
    mutationFn: (decision: "approve" | "decline") =>
      readJournal(
        path,
        contextRepairList,
        new AbortController().signal,
        { experiment_id: experiment.experiment_id, decision },
        csrf,
      ),
    retry: false,
    onSuccess: async (experiments) => {
      cache.setQueryData(["context-repairs", selection], experiments);
      await cache.invalidateQueries({ queryKey: ["findings"] });
      await cache.invalidateQueries({ queryKey: ["context-repairs"] });
    },
  });
  const busy = submit.isPending || submit.isSuccess;
  return (
    <section
      aria-label="Repair decision"
      className="grid gap-3 rounded-md border border-rule bg-muted/5 p-4"
    >
      <h3>Apply this recall patch?</h3>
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
          Could not confirm the decision. Reopen the experiment to check its
          latest status.
        </p>
      )}
    </section>
  );
}

function Experiment({
  experiment,
  selection,
}: {
  experiment: ContextRepair;
  selection: string;
}) {
  return (
    <article className="comparison" aria-label="Context repair experiment">
      <header
        className="experiment-result"
        data-outcome={
          experiment.state === "complete" ? "passed" : "inconclusive"
        }
      >
        <h3>{stateLabels[experiment.state]}</h3>
      </header>
      <section className="comparison-task" aria-label="Original task">
        <h4>{experiment.question}</h4>
        <section aria-label="Original answer" className="memory-error-alert">
          <strong>Original answer</strong>
          <RecordedMarkdown text={experiment.original_answer} />
        </section>
      </section>
      <section aria-label="Expected answer" className="comparison-limit">
        <h3>Expected answer after repair</h3>
        <RecordedMarkdown text={experiment.expected_answer} />
        <p className="text-muted">
          This is the repair plan&apos;s prediction. Approval runs the isolated
          experiment and records the actual repaired answer separately.
        </p>
      </section>
      <RecallPatch experiment={experiment} />
      {experiment.state === "awaiting_decision" && (
        <RepairDecision experiment={experiment} selection={selection} />
      )}
      {experiment.repaired_answer && (
        <section aria-label="Repaired answer" className="repair-success-alert">
          <strong>Repaired answer</strong>
          <RecordedMarkdown text={experiment.repaired_answer} />
        </section>
      )}
      {experiment.detail && <p className="text-warn">{experiment.detail}</p>}
    </article>
  );
}

/** Show persisted recall experiments and wait for the user's explicit approval. */
export function ContextRepairExperiments({
  selection,
  result,
  error,
}: {
  selection: string;
  result: ContextRepairList | undefined;
  error: Error | null;
}) {
  return (
    <section
      className="finding-section"
      id="context-repair"
      aria-label="Experiment verification"
    >
      <h2>Repair Experiment</h2>
      {!result && !error && <Loading>Reading the recall experiment…</Loading>}
      {error && <ReadError error={error} />}
      {!error && result?.experiments.length === 0 && (
        <Unknown>No context repair experiment has been registered.</Unknown>
      )}
      {!error &&
        result?.experiments.map((experiment) => (
          <Experiment
            key={experiment.experiment_id}
            experiment={experiment}
            selection={selection}
          />
        ))}
    </section>
  );
}
