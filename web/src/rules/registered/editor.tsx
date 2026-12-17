import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useEffect, useRef, useState, type SubmitEvent } from "react";
import { useCsrf } from "../../app/session-context";
import { readJournal } from "../../journal/client";
import {
  checkTemplates,
  ruleReference,
  type CheckRule,
  type RegisteredApproval,
  type RegisteredDefinition,
} from "../../journal/evidence/check";
import { ReadError } from "../../ui/status";

/** Edit an operator's question and select when recorded evidence is checked. */
export function RegisteredCheckEditor({
  source,
  existing,
  close,
  saved,
  disabled,
}: {
  source: string;
  existing?: { binding: CheckRule; definition: RegisteredDefinition };
  close: () => void;
  saved: (approval: CheckRule["rule"]) => void;
  disabled?: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const csrf = useCsrf();
  const cache = useQueryClient();
  const templates = useQuery({
    queryKey: ["check-templates"],
    queryFn: ({ signal }) =>
      readJournal("checks/templates", checkTemplates, signal),
  });
  const [name, setName] = useState<string>();
  const [statement, setStatement] = useState<string>();
  const [mode, setMode] = useState<CheckRule["mode"]>(
    existing?.binding.mode ?? "selected",
  );
  const [startingPoint, setStartingPoint] = useState<string>();
  const submission = useRef<{ body: RegisteredApproval; key: string }>(null);
  const selected =
    templates.data?.find(({ name }) => name === startingPoint) ??
    templates.data?.[0];
  const initial = existing?.definition ?? selected;
  const question = statement ?? initial?.statement ?? "";
  const title = name ?? existing?.binding.name ?? selected?.name ?? "";
  const save = useMutation({
    mutationFn: (approval: RegisteredApproval) =>
      readJournal(
        "checks/approvals",
        ruleReference,
        new AbortController().signal,
        approval,
        csrf,
      ),
    onSuccess: async (approval) => {
      await cache.invalidateQueries({ queryKey: ["check-rules"] });
      saved(approval);
    },
  });
  const disable = useMutation({
    mutationFn: (approval: CheckRule["rule"]) =>
      readJournal(
        "checks/approvals/revoke",
        ruleReference,
        new AbortController().signal,
        approval,
        csrf,
      ),
    onSuccess: async () => {
      await cache.invalidateQueries({ queryKey: ["check-rules"] });
      disabled?.();
    },
  });
  const saving = save.isPending || disable.isPending;

  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!initial || !question.trim() || !title.trim() || saving) return;
    const fields: Omit<RegisteredApproval, "request_id"> = {
      preset: initial.preset,
      name: title.trim(),
      question:
        question.trim() === initial.statement
          ? initial.question
          : { kind: "custom", text: question.trim() },
      source_id: source,
      mode,
      replaces: existing?.binding.rule ?? null,
    };
    const key = JSON.stringify(fields);
    if (submission.current?.key !== key) {
      submission.current = {
        body: { ...fields, request_id: crypto.randomUUID() },
        key,
      };
    }
    save.mutate(submission.current.body);
  }

  return (
    <dialog
      ref={dialog}
      className="fixed inset-y-0 right-0 left-auto m-0 h-dvh max-h-none w-full max-w-xl border-l border-rule bg-surface p-0 shadow-xl backdrop:bg-ink/25"
      aria-labelledby="registered-check-title"
      onCancel={(event) => {
        event.preventDefault();
        if (!saving) close();
      }}
    >
      <header className="sticky top-0 z-10 flex items-center justify-between border-b border-rule bg-surface px-5 py-4">
        <h2 id="registered-check-title" className="text-xl font-semibold">
          {existing ? "Edit check" : "New check"}
        </h2>
        <button
          type="button"
          className="button quiet icon-button"
          aria-label="Close check settings"
          disabled={saving}
          onClick={close}
        >
          <X aria-hidden="true" size={19} />
        </button>
      </header>
      <form className="grid gap-5 p-5" onSubmit={submit}>
        {!existing && templates.data && (
          <label className="field">
            Start from a preset
            <select
              value={selected?.name ?? ""}
              onChange={(event) => {
                setStartingPoint(event.currentTarget.value);
                setName(undefined);
                setStatement(undefined);
              }}
            >
              {templates.data.map(({ name }) => (
                <option key={name}>{name}</option>
              ))}
            </select>
          </label>
        )}
        {templates.isError && <ReadError error={templates.error} />}
        <label className="field">
          Check name
          <input
            required
            value={title}
            maxLength={100}
            onChange={(event) => {
              setName(event.currentTarget.value);
            }}
          />
        </label>
        <label className="field">
          What should this check?
          <textarea
            className="w-full min-w-0 rounded-md border border-rule bg-surface px-2.5 py-2 text-sm font-normal text-ink"
            required
            rows={4}
            value={question}
            maxLength={1024}
            onChange={(event) => {
              setStatement(event.currentTarget.value);
            }}
          />
        </label>
        <details className="content-field">
          <summary>Evidence used by this check</summary>
          <dl className="content-part detail-stack">
            <div>
              <dt className="font-medium">Stored memory</dt>
              <dd>The exact version confirmed by the backend write.</dd>
            </div>
            <div>
              <dt className="font-medium">Verified source</dt>
              <dd>
                The original messages and any earlier messages or memories
                included in the extraction.
              </dd>
            </div>
          </dl>
          <p className="content-part text-muted">
            A missing link or incomplete source leaves the check inconclusive.
          </p>
        </details>
        <fieldset className="detail-stack">
          <legend className="mb-2 font-medium">When should it run?</legend>
          <label className="flex items-start gap-2">
            <input
              className="mt-1"
              type="radio"
              name="trigger"
              checked={mode === "selected"}
              onChange={() => {
                setMode("selected");
              }}
            />
            <span>When I select a recording</span>
          </label>
          <label className="flex items-start gap-2">
            <input
              className="mt-1"
              type="radio"
              name="trigger"
              checked={mode === "continuous"}
              onChange={() => {
                setMode("continuous");
              }}
            />
            <span>
              When a memory is written
              <span className="block text-sm text-muted">
                Checks new writes after you save. Text judgments wait for
                independent review.
              </span>
            </span>
          </label>
        </fieldset>
        {save.isError && <ReadError error={save.error} />}
        {disable.isError && <ReadError error={disable.error} />}
        <div className="flex flex-wrap items-center gap-3">
          <button
            className="button primary"
            type="submit"
            disabled={!initial || saving}
          >
            {save.isPending ? "Saving…" : "Save check"}
          </button>
          {existing && (
            <button
              type="button"
              className="button quiet"
              disabled={saving}
              onClick={() => {
                disable.mutate(existing.binding.rule);
              }}
            >
              Disable check
            </button>
          )}
        </div>
      </form>
    </dialog>
  );
}
