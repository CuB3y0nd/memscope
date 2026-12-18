import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { Activity } from "lucide-react";
import { useState } from "react";
import { readJournal } from "../../journal/client";
import {
  operations,
  type Budget,
  type Operations,
} from "../../journal/operations";
import { Loading, ReadError } from "../../ui/status";

import { BudgetEditor } from "./budget";
import { UsageBreakdown } from "./usage";

const onlineStatus = {
  manual_only: "Manual only",
  limit_reached: "Credit limit reached",
  pending_receipt: "Waiting for a receipt",
};

/** Show usage and pending work without exposing individual jobs or launching a model. */
export function OperationsPanel() {
  const status = useQuery({
    queryKey: ["operations"],
    queryFn: ({ signal }) => readJournal("operations", operations, signal),
  });
  return (
    <section
      className="surface setup-section"
      aria-labelledby="operations-title"
    >
      <div className="section-head">
        <h2 id="operations-title">
          <Activity aria-hidden="true" size={18} /> Operations
        </h2>
      </div>
      <div className="section-body detail-stack">
        {status.isPending && <Loading>Reading usage and limits…</Loading>}
        {status.isError && <ReadError error={status.error} />}
        {status.isSuccess && <OperationsSummary data={status.data} />}
      </div>
    </section>
  );
}

function OperationsSummary({ data }: { data: Operations }) {
  const [editing, setEditing] = useState<Budget>();
  const { checks, usage, budget: saved } = data;
  return (
    <>
      <dl className="capabilities">
        <div>
          <dt>Pending checks</dt>
          <dd>{checks.pending}</dd>
          {checks.oldest_seconds !== null && (
            <dd className="col-span-full text-sm text-muted">
              Oldest pending check · {checks.oldest_seconds} seconds
            </dd>
          )}
        </div>
        <div>
          <dt>Inconclusive checks</dt>
          <dd>{checks.inconclusive}</dd>
        </div>
        <div>
          <dt>Online work</dt>
          <dd>{onlineStatus[data.online]}</dd>
        </div>
      </dl>
      {(checks.pending !== "0" || checks.inconclusive !== "0") && (
        <Link className="evidence-link" to="/checks" search={{ queue: true }}>
          Review outstanding checks
        </Link>
      )}
      <UsageBreakdown usage={usage} />
      <div className="detail-stack border-t border-rule pt-3">
        <h3>Operator budget</h3>
        <p className="text-sm text-muted">
          Included quota is unknown. The credit limit applies across this
          Journal. Codex cannot enforce a spending limit within a turn. Each
          online run requires manual approval.
        </p>
        {editing ? (
          <BudgetEditor
            initial={editing}
            stale={editing.revision !== saved.revision}
            close={() => {
              setEditing(undefined);
            }}
          />
        ) : (
          <>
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
    </>
  );
}
