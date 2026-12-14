import { useQuery } from "@tanstack/react-query";
import { readJournal } from "../journal/client";
import { checkRules } from "../journal/evidence/check";
import { Loading, ReadError } from "../ui/status";
import { RunCheckButton } from "./run-check";

const subjectLabels = {
  task_result: "Task result",
  retrieval: "Recall",
  state_observed: "State snapshot",
  context_use: "Model request",
};

/** Show actual approved declarations and their check entry points. */
export function Rules() {
  const approved = useQuery({
    queryKey: ["check-rules"],
    queryFn: ({ signal }) => readJournal("specifications", checkRules, signal),
  });
  return (
    <div className="section-body detail-stack">
      {approved.isPending && <Loading>Loading approved rules…</Loading>}
      {approved.isError && <ReadError error={approved.error} />}
      {approved.isSuccess && !approved.data.length && (
        <p>No approved rules yet.</p>
      )}
      {approved.isSuccess && approved.data.length > 0 && (
        <ul className="divide-y divide-rule">
          {approved.data.map((rule) => (
            <li
              key={rule.rule.id}
              className="flex flex-wrap items-center justify-between gap-3 py-3"
            >
              <div>
                <h3 className="font-semibold">{rule.name}</h3>
                <p className="text-muted">
                  {subjectLabels[rule.subject_kind]} ·{" "}
                  {rule.mode === "continuous" ? "Continuous" : "Selected"} ·
                  revision {rule.rule.revision}
                </p>
              </div>
              <RunCheckButton entry={{ rule }} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
