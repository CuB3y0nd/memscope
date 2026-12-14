import { useState } from "react";
import type { CheckRule } from "../journal/evidence/check";
import { Loading, ReadError } from "../ui/status";
import { ruleLabel, useApprovedRules } from "./approval";
import { ApprovedRule } from "./explanation";
import { RunCheckButton } from "./run-check";

const subjects = {
  task_result: "Task results",
  retrieval: "Recalled memories",
  state_observed: "Memory snapshots",
  context_use: "Memory sent to the model",
};

/** List approved rules and their scope. Open a rule to review it or test a recording. */
export function Rules() {
  const approved = useApprovedRules();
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
            <li key={rule.rule.id} className="py-3">
              <RuleItem rule={rule} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function RuleItem({ rule }: { rule: CheckRule }) {
  const [open, setOpen] = useState(false);
  return (
    <details
      onToggle={(event) => {
        setOpen(event.currentTarget.open);
      }}
    >
      <summary className="cursor-pointer font-medium">
        {ruleLabel(rule.name)}
      </summary>
      <p className="ms-4 text-sm text-muted">
        {subjects[rule.subject_kind]} ·{" "}
        {rule.mode === "continuous" ? "Continuous" : "On demand"}
      </p>
      {open && (
        <div className="detail-stack ms-4 mt-3">
          <ApprovedRule rule={rule.rule} />
          <p className="text-muted">
            {rule.mode === "continuous"
              ? "Checks matching new recordings after approval."
              : "Checks a recording when someone selects it."}
          </p>
          <RunCheckButton entry={{ rule }} />
        </div>
      )}
    </details>
  );
}
