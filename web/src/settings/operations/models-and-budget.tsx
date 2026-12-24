import { useQuery } from "@tanstack/react-query";
import { SlidersHorizontal } from "lucide-react";
import { useState } from "react";
import { readJournal } from "../../journal/client";
import {
  operations,
  type Budget,
  type Operations,
} from "../../journal/operations";
import { Loading, ReadError } from "../../ui/status";

import { BudgetEditor } from "./budget";

const onlineStatus = {
  manual_only: "Manual only",
  estimated: "Automatic · estimated cost",
  paused: "Paused · credits off",
  limit_reached: "Credit limit reached",
  pending_receipt: "Waiting for a receipt",
};

/** Manage the deployment’s Codex profiles and spending settings. */
export function ModelsAndBudget() {
  const status = useQuery({
    queryKey: ["operations"],
    queryFn: ({ signal }) => readJournal("operations", operations, signal),
  });
  return (
    <section
      className="surface settings-section"
      aria-labelledby="models-budget"
    >
      <div className="section-head">
        <h2 id="models-budget">
          <SlidersHorizontal aria-hidden="true" size={18} /> Models and Budget
        </h2>
      </div>
      <div className="section-body detail-stack">
        {status.isPending && <Loading>Reading model settings…</Loading>}
        {status.isError && <ReadError error={status.error} />}
        {status.isSuccess && <OperationsSummary data={status.data} />}
      </div>
    </section>
  );
}

function OperationsSummary({ data }: { data: Operations }) {
  const [editing, setEditing] = useState<Budget>();
  const { budget: saved } = data;
  return (
    <div className="detail-stack">
      <p className="text-sm text-muted">{onlineStatus[data.online]}</p>
      <p className="text-sm text-muted">
        {data.online === "manual_only"
          ? "Each online run needs approval. "
          : "Only enrolled checks can start online work automatically. "}
        Codex may use included quota or Credits. The estimated limit stops new
        requests. An active request can exceed it.
      </p>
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
        <>
          <dl className="grid grid-cols-2 gap-2 text-sm">
            <div>
              <dt>Analyst</dt>
              <dd>
                {data.models.find(
                  (model) => model.model === saved.analyst.model,
                )?.label ?? saved.analyst.model}
                {" · "}
                <span className="capitalize">
                  {saved.analyst.reasoning || "Default"}
                </span>
              </dd>
            </div>
            <div>
              <dt>Reviewer</dt>
              <dd>
                {data.models.find(
                  (model) => model.model === saved.reviewer.model,
                )?.label ?? saved.reviewer.model}
                {" · "}
                <span className="capitalize">
                  {saved.reviewer.reasoning || "Default"}
                </span>
              </dd>
            </div>
          </dl>
          <p role="status">
            {saved.allow_credits
              ? `Credit limit ${saved.credit_limit}`
              : "Credit spending off"}
            {" · "}Deadline {saved.deadline_seconds} seconds
          </p>
          <button
            type="button"
            className="button"
            onClick={() => {
              setEditing(saved);
            }}
          >
            Edit budget
          </button>
        </>
      )}
    </div>
  );
}
