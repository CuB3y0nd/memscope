import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useCsrf } from "../../app/session-context";
import { JournalError, readJournal } from "../../journal/client";
import {
  budget,
  type AccountModel,
  operations,
  type Budget,
  type ModelProfile,
} from "../../journal/operations";
import { ReadError } from "../../ui/status";

/** Save a budget against the exact revision the operator reviewed. */
export function BudgetEditor({
  initial,
  models,
  stale,
  close,
}: {
  initial: Budget;
  models: AccountModel[];
  stale: boolean;
  close: () => void;
}) {
  const [allowed, setAllowed] = useState(initial.allow_credits);
  // This draft is hidden until the operator opts in. The saved limit stays
  // zero unless the operator explicitly enables Credits and confirms the form.
  const [limit, setLimit] = useState(
    initial.credit_limit === "0" ? "5" : initial.credit_limit,
  );
  const [deadline, setDeadline] = useState(String(initial.deadline_seconds));
  const [unpriced, setUnpriced] = useState(String(initial.unpriced_call_limit));
  const [analyst, setAnalyst] = useState(initial.analyst);
  const [reviewer, setReviewer] = useState(initial.reviewer);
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
    unpriced_call_limit: Number(unpriced),
    deadline_seconds: Number(deadline),
    analyst,
    reviewer,
  });
  const invalidLimit = next.error?.issues.some(
    (issue) => issue.path[0] === "credit_limit",
  );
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
        <h4>Model profiles</h4>
        {models.length === 0 && (
          <p className="text-sm text-muted">
            Subscription account models are unavailable.
          </p>
        )}
        <div className="grid gap-4 sm:grid-cols-2">
          <ProfileFields
            role="Analyst"
            value={analyst}
            models={models}
            change={setAnalyst}
          />
          <ProfileFields
            role="Reviewer"
            value={reviewer}
            models={models}
            change={setReviewer}
          />
        </div>
        <h4>Credits and deadline</h4>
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
        <label className="field">
          Unpriced call limit
          <input
            type="number"
            min={0}
            max={64}
            required
            value={unpriced}
            onChange={(event) => {
              setUnpriced(event.currentTarget.value);
            }}
          />
          <span className="text-sm font-normal text-muted">
            Bounds Kimi calls without inventing a price. Zero disables them.
          </span>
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
          Allow spending credits from the connected Codex account
        </label>
        {allowed && (
          <label className="field">
            Credit limit
            <input
              type="text"
              inputMode="decimal"
              aria-invalid={invalidLimit}
              required
              value={limit}
              onChange={(event) => {
                setLimit(event.currentTarget.value);
              }}
            />
            {invalidLimit && (
              <span className="text-sm font-normal text-danger">
                Enter a positive amount with up to ten whole digits and six
                decimal places.
              </span>
            )}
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

/** Select the model and supported reasoning settings for one role. */
function ProfileFields({
  role,
  value,
  models,
  change,
}: {
  role: "Analyst" | "Reviewer";
  value: ModelProfile;
  models: AccountModel[];
  change: (next: ModelProfile) => void;
}) {
  const selected = models.find((model) => model.model === value.model);
  const efforts = selected?.efforts ?? [];
  return (
    <fieldset className="detail-stack" disabled={models.length === 0}>
      <legend>{role}</legend>
      <label className="field">
        <span className="sr-only">{role} model</span>
        <select
          value={value.model}
          onChange={(event) => {
            const choice = models.find(
              (model) => model.model === event.currentTarget.value,
            );
            if (choice)
              change({
                model: choice.model,
                reasoning: choice.efforts.includes("medium")
                  ? "medium"
                  : choice.default_effort,
              });
          }}
        >
          {!selected && (
            <option value={value.model}>{value.model} (unavailable)</option>
          )}
          {models.map((choice) => (
            <option key={choice.model} value={choice.model}>
              {choice.label}
            </option>
          ))}
        </select>
      </label>
      <label className="field">
        <span className="sr-only">{role} reasoning</span>
        <select
          value={value.reasoning}
          disabled={efforts.length === 0}
          onChange={(event) => {
            const reasoning = event.currentTarget.value;
            if (efforts.includes(reasoning)) change({ ...value, reasoning });
          }}
        >
          {!efforts.includes(value.reasoning) && (
            <option value={value.reasoning}>
              {value.reasoning ? `${value.reasoning} (unavailable)` : "Default"}
            </option>
          )}
          {efforts.map((effort) => (
            <option key={effort} value={effort}>
              {effort === "xhigh"
                ? "Extra high"
                : effort.charAt(0).toUpperCase() + effort.slice(1)}
            </option>
          ))}
        </select>
      </label>
    </fieldset>
  );
}
