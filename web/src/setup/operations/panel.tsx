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
  estimated: "Automatic · bounded online work",
  paused: "Paused · online work off",
  limit_reached: "Online request limit reached",
  pending_receipt: "Waiting for a receipt",
};

/** Show usage and pending work without exposing individual jobs or launching a model. */
export function OperationsPanel() {
  const status = useQuery({
    queryKey: ["operations"],
    refetchInterval: 30_000,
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
          View outstanding checks
        </Link>
      )}
      <UsageBreakdown usage={usage} />
      <div className="detail-stack border-t border-rule pt-3">
        <h3>Models and budget</h3>
        <p className="text-sm text-muted">
          {data.online === "manual_only"
            ? "Each online run needs approval. "
            : "Only enrolled checks can start online work automatically. "}
          Codex may use included quota or Credits. The estimated limit stops new
          requests. Kimi calls without a published price use their separate
          count limit. Active requests can exceed either boundary.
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
              {" · "}
              {saved.unpriced_call_limit > 0
                ? `${String(saved.unpriced_call_limit)} unpriced calls`
                : "Unpriced calls off"}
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
