import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState, type SubmitEvent } from "react";
import { useCsrf } from "../../app/session-context";
import { JournalError, readJournal } from "../../journal/client";
import {
  checkPreview,
  checkReference,
  type CheckApproval,
  type CheckTemplate,
  type EventRef,
  type RegisteredApproval,
  type RegisteredDefinition,
} from "../../journal/evidence/check";
import { Loading, ReadError } from "../../ui/status";
import { EvidencePreview } from "../preview";
import { profileEvidence, sourceName, triggerLabel } from "./profiles";
import { RecordingPicker } from "../run/recordings";
import { InvestigationFields } from "./settings";

/** The published source binding and editable definition of the same revision. */
export type SavedCheck = {
  binding: CheckApproval;
  definition: RegisteredDefinition;
};

/** Hand the confirmed reference back to the initiating check or activity view. */
export type OnApproval = (approval: CheckApproval["check"]) => void;

/** Keep the draft and its evidence preview tied to the same approval. */
export function CheckForm({
  template,
  source,
  existing,
  recording,
  saved,
  disabled,
  setBusy,
}: {
  template: CheckTemplate;
  source: string;
  existing: SavedCheck | undefined;
  recording: EventRef | undefined;
  saved: OnApproval;
  disabled: (() => void) | undefined;
  setBusy: (busy: boolean) => void;
}) {
  const csrf = useCsrf();
  const cache = useQueryClient();
  const [name, setName] = useState(existing?.binding.name ?? template.name);
  const [question, setQuestion] = useState(
    existing?.definition.statement ?? template.statement,
  );
  const [mode, setMode] = useState<CheckApproval["mode"]>(
    existing?.binding.mode ?? "selected",
  );
  const [investigation, setInvestigation] = useState(
    existing?.definition.investigation ?? template.investigation,
  );
  const [attestation, setAttestation] = useState(
    existing?.definition.attestation_allowed ?? false,
  );
  const [empty, setEmpty] = useState(
    existing?.definition.empty_reference_allowed ?? false,
  );
  const [selected, setSelected] = useState(recording);
  const [showPreview, setShowPreview] = useState(recording !== undefined);
  const submission = useRef<{ body: RegisteredApproval; key: string }>(null);
  const [preview, setPreview] = useState<{
    approval: RegisteredApproval;
    subject: EventRef;
    key: string;
  }>();
  const mutation = useMutation({
    mutationFn: (request: RegisteredApproval | CheckApproval["check"]) =>
      readJournal(
        "request_id" in request
          ? "checks/approvals"
          : "checks/approvals/revoke",
        checkReference,
        new AbortController().signal,
        request,
        csrf,
      ),
    onMutate: () => {
      setBusy(true);
    },
    onSuccess: async (approval, request) => {
      await cache.invalidateQueries({ queryKey: ["check-approvals"] });
      if ("request_id" in request) saved(approval);
      else disabled?.();
    },
    onSettled: () => {
      setBusy(false);
    },
  });
  const fields: Omit<RegisteredApproval, "request_id"> = {
    name: name.trim(),
    source_id: source,
    mode,
    preset: template.preset,
    question:
      question.trim() === template.statement
        ? template.question
        : { kind: "custom", text: question.trim() },
    investigation: {
      trigger: investigation.trigger,
      initial_evidence: investigation.initial_evidence,
      ...(template.investigation_evidence.length
        ? { question: investigation.question?.trim() || null }
        : {}),
    },
    replaces: existing?.binding.check ?? null,
    ...(template.requires_reference
      ? {
          attestation_allowed: attestation,
          empty_reference_allowed: empty,
          fact_supply_verified:
            existing?.definition.fact_supply_verified ?? false,
        }
      : {}),
  };
  const key = JSON.stringify(fields);
  const bytes = (text: string) =>
    new TextEncoder().encode(text.trim()).byteLength;
  const tooLong =
    bytes(name) > 100 ||
    bytes(question) > 1024 ||
    bytes(investigation.question ?? "") > 1024;
  const valid = Boolean(fields.name && question.trim() && !tooLong);
  const busy = mutation.isPending;

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!valid || busy) return;
    if (submission.current?.key !== key) {
      submission.current = {
        key,
        body: { ...fields, request_id: crypto.randomUUID() },
      };
    }
    mutation.mutate(submission.current.body);
  }

  return (
    <form className="detail-stack" onSubmit={submit}>
      <fieldset disabled={busy} className="detail-stack">
        <label className="field">
          Check name
          <input
            required
            value={name}
            maxLength={100}
            onChange={(event) => {
              setName(event.currentTarget.value);
            }}
          />
        </label>
        <label className="field">
          Check question
          <textarea
            required
            rows={3}
            maxLength={1024}
            value={question}
            readOnly={!template.custom_question}
            onChange={(event) => {
              setQuestion(event.currentTarget.value);
            }}
          />
        </label>
        <section className="space-y-1 border-s-2 border-accent ps-3">
          <h3>{sourceName(template.subject_kind)}</h3>
          <p className="max-w-[72ch] text-sm text-muted">
            {profileEvidence[template.preset]}
          </p>
        </section>
        <label className="field">
          Queue a check
          <select
            value={mode}
            disabled={!template.continuous}
            onChange={(event) => {
              setMode(
                event.currentTarget.value === "continuous"
                  ? "continuous"
                  : "selected",
              );
            }}
          >
            <option value="selected">
              {triggerLabel("selected", template.subject_kind)}
            </option>
            {template.continuous && (
              <option value="continuous">
                {triggerLabel("continuous", template.subject_kind)}
              </option>
            )}
          </select>
        </label>
        <p className="text-sm text-muted">
          {template.preset === "task_completion"
            ? "Core checks the recorded outcome locally. No model is needed."
            : "Checks that need independent review wait in the queue. Sending evidence to a model requires separate authorization and may use credits."}
        </p>
        {template.requires_reference && (
          <fieldset className="detail-stack">
            <legend className="mb-2 font-medium">Independent reference</legend>
            <p className="text-sm text-muted">
              Approve a reference for each selected recording. A missing
              reference leaves the check inconclusive.
            </p>
            <label className="flex items-start gap-2">
              <input
                className="mt-1 accent-accent"
                type="checkbox"
                checked={attestation}
                onChange={(event) => {
                  setAttestation(event.currentTarget.checked);
                }}
              />
              Allow my independent statement as a reference
            </label>
            <label className="flex items-start gap-2">
              <input
                className="mt-1 accent-accent"
                type="checkbox"
                checked={empty}
                onChange={(event) => {
                  setEmpty(event.currentTarget.checked);
                }}
              />
              Allow explicit approval of an empty reference
            </label>
          </fieldset>
        )}
        <details
          open={showPreview}
          onToggle={(event) => {
            setShowPreview(event.currentTarget.open);
          }}
          className="content-field"
        >
          <summary>Preview on recorded evidence</summary>
          <div className="content-part detail-stack">
            <p className="text-sm text-muted">
              A preview only reads the Journal. It does not approve the check or
              contact a reviewer.
            </p>
            {showPreview && !recording && (
              <RecordingPicker
                source={source}
                kind={template.subject_kind}
                selected={selected}
                select={(next) => {
                  setSelected(next);
                  setPreview(undefined);
                  return true;
                }}
              />
            )}
            <button
              type="button"
              className="button"
              disabled={!valid || !selected}
              onClick={() => {
                if (selected)
                  setPreview({
                    approval: { ...fields, request_id: crypto.randomUUID() },
                    subject: selected,
                    key,
                  });
              }}
            >
              Preview check
            </button>
            {showPreview && preview?.key === key && (
              <PreviewRead
                approval={preview.approval}
                subject={preview.subject}
              />
            )}
          </div>
        </details>
        {template.investigation_evidence.length > 0 && (
          <InvestigationFields
            value={investigation}
            available={template.investigation_evidence}
            update={setInvestigation}
          />
        )}
      </fieldset>
      {tooLong && (
        <p role="alert" className="text-danger">
          Use at most 100 UTF-8 bytes for the name and 1,024 for each question.
        </p>
      )}
      {mutation.isError &&
        (mutation.error instanceof JournalError &&
        mutation.error.status === 409 ? (
          <p role="alert" className="text-danger">
            The approval changed. Reopen the current check before editing.
          </p>
        ) : (
          <ReadError error={mutation.error} />
        ))}
      <div className="sticky bottom-0 flex flex-wrap items-center gap-3 border-t border-rule bg-surface py-3">
        <button
          type="submit"
          className="button primary"
          disabled={!valid || busy}
        >
          {busy ? "Saving…" : existing ? "Approve revision" : "Approve check"}
        </button>
        {existing && (
          <button
            type="button"
            className="button quiet"
            disabled={busy}
            onClick={() => {
              if (
                window.confirm(
                  "Disable this check? Earlier results will keep their approved question.",
                )
              )
                mutation.mutate(existing.binding.check);
            }}
          >
            Disable check
          </button>
        )}
      </div>
    </form>
  );
}

function PreviewRead({
  approval,
  subject,
}: {
  approval: RegisteredApproval;
  subject: EventRef;
}) {
  const csrf = useCsrf();
  const preview = useQuery({
    queryKey: ["check-preview", approval.request_id, subject],
    queryFn: ({ signal }) =>
      readJournal(
        "checks/preview",
        checkPreview,
        signal,
        { approval, subject },
        csrf,
      ),
  });
  if (preview.isPending) return <Loading>Reading check evidence…</Loading>;
  if (preview.isError) return <ReadError error={preview.error} />;
  return (
    <EvidencePreview
      preview={preview.data}
      sourceCheck={approval.preset === "source_fidelity"}
    />
  );
}
