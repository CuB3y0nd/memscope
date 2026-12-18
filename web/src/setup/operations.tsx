import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { Activity } from "lucide-react";
import { useState } from "react";
import { useCsrf } from "../app/session-context";
import { JournalError, readJournal } from "../journal/client";
import {
  budget,
  operations,
  type Budget,
  type Operations,
} from "../journal/operations";
import { Loading, ReadError } from "../ui/status";

const onlineStatus = {
  manual_only: "Manual only",
  limit_reached: "Credit limit reached",
  pending_receipt: "Waiting for a receipt",
};

const purpose = {
  review: "Independent review",
  investigation: "Investigation",
  control: "Original copy",
  treatment: "Corrected copy",
  recheck: "Demo recheck",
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
      {usage.length === 0 ? (
        <p className="text-sm text-muted">No usage recorded yet.</p>
      ) : (
        <details className="content-field">
          <summary>Usage by model and purpose</summary>
          <div className="content-part detail-stack">
            {usage.map((row) => (
              <MeasuredUsage
                key={JSON.stringify([row.purpose, row.provider, row.model])}
                row={row}
              />
            ))}
          </div>
        </details>
      )}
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

function MeasuredUsage({ row }: { row: Operations["usage"][number] }) {
  const incomplete = row.incomplete !== "0";
  function tokens(amount: string) {
    if (!incomplete) return amount;
    return amount === "0" ? "Unconfirmed" : `At least ${amount}`;
  }
  return (
    <section>
      <h3 className="wrap-anywhere">
        {purpose[row.purpose]} · {row.provider === "local" ? "Local" : "Codex"}{" "}
        · {row.model}
      </h3>
      {incomplete && (
        <p className="text-sm text-muted">
          Some token counts are missing. Reported totals are lower bounds.
        </p>
      )}
      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-3 text-sm [&_dt]:text-muted [&_dd]:font-medium [&_dd]:wrap-anywhere [&_dd]:tabular-nums">
        <div>
          <dt>Attempts</dt>
          <dd>{row.attempts}</dd>
        </div>
        <div>
          <dt>Failed</dt>
          <dd>{row.failed}</dd>
        </div>
        <div>
          <dt>Incomplete</dt>
          <dd>{row.incomplete}</dd>
        </div>
        <div>
          <dt>Input tokens</dt>
          <dd>{tokens(row.input_tokens)}</dd>
        </div>
        <div>
          <dt>Cached input</dt>
          <dd>{tokens(row.cached_input_tokens)}</dd>
        </div>
        <div>
          <dt>Output tokens</dt>
          <dd>{tokens(row.output_tokens)}</dd>
        </div>
        <div>
          <dt>Elapsed</dt>
          <dd>{row.elapsed_ms} ms</dd>
        </div>
        {row.provider === "codex" && (
          <>
            <div>
              <dt>Estimated credits</dt>
              <dd>{row.estimated_credits ?? "Unknown"}</dd>
            </div>
            <div>
              <dt>Charged credits</dt>
              <dd>{row.charged_credits ?? "Unknown"}</dd>
            </div>
          </>
        )}
      </dl>
    </section>
  );
}

function BudgetEditor({
  initial,
  stale,
  close,
}: {
  initial: Budget;
  stale: boolean;
  close: () => void;
}) {
  const [allowed, setAllowed] = useState(initial.allow_credits);
  const [limit, setLimit] = useState(initial.credit_limit);
  const [deadline, setDeadline] = useState(String(initial.deadline_seconds));
  const csrf = useCsrf();
  const cache = useQueryClient();
  const update = useMutation({
    mutationFn: (body: Budget) =>
      readJournal(
        "operations/budget",
        operations,
        new AbortController().signal,
        body,
        csrf,
      ),
    onSuccess: async (next) => {
      await cache.cancelQueries({ queryKey: ["operations"] });
      cache.setQueryData(["operations"], next);
      close();
    },
    onError: () => {
      void cache.invalidateQueries({ queryKey: ["operations"] });
    },
  });
  const conflict =
    stale ||
    (update.error instanceof JournalError && update.error.status === 409);
  const next = budget.safeParse({
    revision: initial.revision,
    allow_credits: allowed,
    credit_limit: allowed ? limit : "0",
    deadline_seconds: Number(deadline),
  });
  return (
    <form
      className="detail-stack"
      onSubmit={(event) => {
        event.preventDefault();
        if (!conflict && next.success && !update.isPending)
          update.mutate(next.data);
      }}
    >
      <fieldset
        className="detail-stack"
        disabled={update.isPending || conflict}
      >
        <label className="field">
          Deadline in seconds
          <input
            type="number"
            min={1}
            max={900}
            required
            value={deadline}
            onChange={(event) => {
              setDeadline(event.currentTarget.value);
            }}
          />
        </label>
        <label className="flex items-start gap-2">
          <input
            className="mt-1 accent-accent"
            type="checkbox"
            checked={allowed}
            onChange={(event) => {
              setAllowed(event.currentTarget.checked);
            }}
          />
          Allow spending credits on manually approved runs
        </label>
        {allowed && (
          <label className="field">
            Credit limit
            <input
              type="text"
              inputMode="decimal"
              required
              value={limit}
              onChange={(event) => {
                setLimit(event.currentTarget.value);
              }}
            />
            <span className="text-sm font-normal text-muted">
              Use up to ten whole digits and six decimal places. The amount must
              be positive.
            </span>
          </label>
        )}
      </fieldset>
      {conflict ? (
        <p role="alert" className="text-danger">
          The budget changed. Cancel and review the current limits before
          editing again.
        </p>
      ) : (
        update.isError && <ReadError error={update.error} />
      )}
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="submit"
          className="button primary"
          disabled={conflict || !next.success || update.isPending}
        >
          {update.isPending ? "Saving…" : "Save budget"}
        </button>
        <button
          type="button"
          className="button quiet"
          disabled={update.isPending}
          onClick={close}
        >
          Cancel
        </button>
      </div>
    </form>
  );
}
