import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { readJournal } from "../../journal/client";
import {
  operations,
  type Budget,
  type Operations,
} from "../../journal/operations";
import { ReadError } from "../../ui/status";
import { SettingsSection } from "../section";
import { BudgetEditor } from "./budget";

const onlineStatus = {
  manual_only: "Manual approval required",
  estimated: "Automatic dispatch enabled",
  paused: "Paused while credit spending is off",
  limit_reached: "Credit limit reached",
  pending_receipt: "Waiting for a receipt",
};

/** Manage both subscription roles with the same deadline and spending policy. */
export function ModelsAndBudget() {
  const status = useQuery({
    queryKey: ["operations"],
    queryFn: ({ signal }) => readJournal("operations", operations, signal),
  });
  return (
    <SettingsSection
      id="models-budget"
      title="Models and Budget"
      description="Choose models for investigation and review, and set the limits for their work."
    >
      {status.isError && (
        <div className="section-body">
          <ReadError error={status.error} />
        </div>
      )}
      {status.isSuccess && <OperationsSummary data={status.data} />}
    </SettingsSection>
  );
}

function OperationsSummary({ data }: { data: Operations }) {
  const [editing, setEditing] = useState<Budget>();
  const { budget: saved } = data;
  const roles = [
    { label: "Analyst", profile: saved.analyst },
    { label: "Reviewer", profile: saved.reviewer },
  ];
  return (
    <>
      <div className="settings-panel-head">
        <div>
          <h3>Subscriptions</h3>
          <p>{onlineStatus[data.online]}</p>
        </div>
        {!editing && (
          <button
            type="button"
            className="button"
            onClick={() => {
              setEditing(saved);
            }}
          >
            Edit settings
          </button>
        )}
      </div>
      {editing ? (
        <BudgetEditor
          models={data.models}
          initial={editing}
          stale={editing.revision !== saved.revision}
          close={() => {
            setEditing(undefined);
          }}
        />
      ) : (
        <dl className="settings-values">
          {roles.map(({ label, profile }) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>
                {data.models.find((model) => model.model === profile.model)
                  ?.label ?? profile.model}
              </dd>
              <dd className="text-xs text-muted">
                {profile.reasoning
                  ? `${profile.reasoning} reasoning`
                  : "Default reasoning"}
              </dd>
            </div>
          ))}
          <div>
            <dt>Credit Spending</dt>
            <dd>
              {saved.allow_credits ? `${saved.credit_limit} Credits` : "Off"}
            </dd>
          </div>
          <div>
            <dt>Unpriced Calls</dt>
            <dd>
              {saved.unpriced_call_limit > 0
                ? `${String(saved.unpriced_call_limit)} calls`
                : "Off"}
            </dd>
          </div>
          <div>
            <dt>Per-Turn Deadline</dt>
            <dd role="status">{saved.deadline_seconds} seconds</dd>
          </div>
        </dl>
      )}
    </>
  );
}
