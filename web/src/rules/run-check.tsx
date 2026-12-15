import { skipToken, useQuery } from "@tanstack/react-query";
import { Play, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useCsrf } from "../app/session-context";
import { eventPreview, eventTitle } from "../evidence/event-title";
import { EvidenceLink } from "../evidence/links";
import { JournalError, readJournal } from "../journal/client";
import { capturedEvent } from "../journal/evidence/references";
import {
  checkPreparation,
  checkRegistration,
  type CheckPreparation,
  type CheckRegistration,
  type CheckRule,
  type CheckSubmission,
  type EventRef,
  type ReferenceApproval,
} from "../journal/evidence/check";
import { eventPage } from "../journal/evidence/event";
import { Loading, ReadError } from "../ui/status";
import { ruleLabel, useApprovedRules } from "./approval";
import { ReferenceForm, ReferenceSummary } from "./reference";

type Entry =
  | { subject: EventRef; kind: CheckRule["subject_kind"]; label: string }
  | { rule: CheckRule };

const checkActions = {
  task_result: "Check this task result",
  retrieval: "Check this recall",
  state_observed: "Check this snapshot",
  context_use: "Check this model request",
  mutation: "Check this memory write",
};

/** Prepare a check from its actual evidence or from an approved rule's details. */
export function RunCheckButton({ entry }: { entry: Entry }) {
  const [open, setOpen] = useState(false);
  const approved = useApprovedRules("subject" in entry);
  const choices =
    "rule" in entry
      ? [entry.rule]
      : (approved.data ?? []).filter(
          (rule) =>
            rule.source_id === entry.subject.source_id &&
            rule.subject_kind === entry.kind,
        );
  if (choices.length === 0) return null;
  return (
    <>
      <button
        type="button"
        className="button quiet self-start"
        onClick={() => {
          setOpen(true);
        }}
      >
        <Play size={15} aria-hidden="true" />
        {"subject" in entry
          ? checkActions[entry.kind]
          : "Test on recorded evidence"}
      </button>
      {open && (
        <RunCheckSheet
          entry={entry}
          choices={choices}
          close={() => {
            setOpen(false);
          }}
        />
      )}
    </>
  );
}

function RunCheckSheet({
  entry,
  choices,
  close,
}: {
  entry: Entry;
  choices: CheckRule[];
  close: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [dirty, setDirty] = useState(false);
  const [ruleId, setRuleId] = useState("");
  const [eventId, setEventId] = useState("");
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);
  const rule =
    choices.find((choice) => choice.rule.id === ruleId) ?? choices[0];
  const events = useQuery({
    queryKey: ["check-subjects", rule?.rule.id],
    queryFn:
      "subject" in entry || !rule
        ? skipToken
        : ({ signal }) =>
            readJournal("events?limit=25&include_runs=true", eventPage, signal),
  });
  const observations =
    events.data?.events.filter(
      (event) =>
        event.source_id === rule?.source_id &&
        event.observation.payload.kind === rule.subject_kind &&
        (event.observation.payload.kind !== "mutation" ||
          event.observation.payload.change === "write"),
    ) ?? [];
  const selected = observations.find(
    (event) => event.observation.event_id === eventId,
  );
  const subject =
    "subject" in entry
      ? entry.subject
      : selected === undefined
        ? undefined
        : {
            source_id: selected.source_id,
            event_id: selected.observation.event_id,
          };

  function closeSheet() {
    if (!dirty || window.confirm("Discard the unsent reference?")) close();
  }

  return (
    <dialog
      ref={dialog}
      className="fixed inset-y-0 right-0 left-auto m-0 h-dvh max-h-none w-full max-w-xl border-l border-rule bg-surface p-0 shadow-xl backdrop:bg-ink/25"
      aria-labelledby="run-check-title"
      onCancel={(event) => {
        event.preventDefault();
        closeSheet();
      }}
    >
      <header className="sticky top-0 flex items-center justify-between border-b border-rule bg-surface px-5 py-4">
        <h2 id="run-check-title" className="text-xl font-semibold">
          {"subject" in entry
            ? checkActions[entry.kind]
            : "Test on recorded evidence"}
        </h2>
        <button
          type="button"
          className="button quiet icon-button"
          aria-label="Close Run check"
          onClick={closeSheet}
        >
          <X aria-hidden="true" size={19} />
        </button>
      </header>
      <div className="detail-stack p-5">
        {"subject" in entry && <p className="text-muted">{entry.label}</p>}
        {choices.length > 1 && (
          <div className="field">
            <label htmlFor="run-check-rule">Rule</label>
            <select
              id="run-check-rule"
              value={rule?.rule.id ?? ""}
              onChange={(event) => {
                if (!dirty || window.confirm("Discard the unsent reference?")) {
                  setDirty(false);
                  setRuleId(event.target.value);
                }
              }}
            >
              {choices.map((option) => (
                <option key={option.rule.id} value={option.rule.id}>
                  {ruleLabel(option.name)}
                </option>
              ))}
            </select>
          </div>
        )}
        {rule && (
          <p>
            Rule <strong>{ruleLabel(rule.name)}</strong>
          </p>
        )}
        {"rule" in entry && (
          <fieldset className="detail-stack">
            <legend className="mb-2 font-medium">
              Choose a recent recording
            </legend>
            {events.isPending && (
              <Loading>Reading recent observations…</Loading>
            )}
            {events.isSuccess && observations.length === 0 && (
              <p className="text-muted">
                No recent recordings match this rule. Open the recording you
                want to check from Workspace.
              </p>
            )}
            <ul className="reference-list">
              {observations.map((event) => (
                <li key={event.observation.event_id} className="detail-stack">
                  <label className="flex items-start gap-2">
                    <input
                      type="radio"
                      name="check-recording"
                      checked={eventId === event.observation.event_id}
                      onChange={() => {
                        if (
                          !dirty ||
                          window.confirm("Discard the unsent reference?")
                        ) {
                          setDirty(false);
                          setEventId(event.observation.event_id);
                        }
                      }}
                    />
                    <span className="min-w-0">
                      <strong>{eventTitle(event.observation.payload)}</strong>{" "}
                      <time dateTime={event.received_at}>
                        {new Date(event.received_at).toLocaleString()}
                      </time>
                      <span className="block line-clamp-2 wrap-anywhere">
                        {eventPreview(event.observation.payload)}
                      </span>
                    </span>
                  </label>
                  {!dirty && (
                    <EvidenceLink
                      reference={capturedEvent(
                        event.source_id,
                        event.observation.event_id,
                      )}
                    >
                      Inspect this recording
                    </EvidenceLink>
                  )}
                </li>
              ))}
            </ul>
          </fieldset>
        )}
        {events.isError && <ReadError error={events.error} />}
        {rule && subject && (
          <PreparedCheck
            key={`${rule.rule.id}:${subject.event_id}`}
            rule={rule}
            subject={subject}
            onDirty={setDirty}
          />
        )}
      </div>
    </dialog>
  );
}

function PreparedCheck({
  rule,
  subject,
  onDirty,
}: {
  rule: CheckRule;
  subject: EventRef;
  onDirty: (dirty: boolean) => void;
}) {
  const csrf = useCsrf();
  const active = useRef<AbortController>(null);
  const [retry, setRetry] = useState<CheckSubmission>();
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<CheckRegistration>();
  const [draftRevision, setDraftRevision] = useState<string>();
  const [failure, setFailure] = useState<string>();
  const prepared = useQuery({
    queryKey: ["prepare-check", rule.rule, subject],
    queryFn: ({ signal }) =>
      readJournal(
        "checks/prepare",
        checkPreparation,
        signal,
        {
          rule: rule.rule,
          subject,
        },
        csrf,
      ),
    retry: false,
  });
  useEffect(() => () => active.current?.abort(), []);

  const currentRevision = prepared.data?.current?.input.revision ?? "missing";
  const staleDraft =
    draftRevision !== undefined && draftRevision !== currentRevision;

  async function submit(request: CheckSubmission) {
    const controller = new AbortController();
    active.current = controller;
    setRetry(request);
    setBusy(true);
    setFailure(undefined);
    try {
      const registered = await readJournal(
        "checks",
        checkRegistration,
        controller.signal,
        request,
        csrf,
      );
      if (controller.signal.aborted) return;
      setRetry(undefined);
      setResult(registered);
      setDraftRevision(undefined);
      onDirty(false);
      void prepared.refetch();
    } catch (error) {
      if (controller.signal.aborted) return;
      if (error instanceof JournalError && error.status < 500) {
        setRetry(undefined);
        if (error.status === 409) {
          setFailure(
            "The approved reference changed. Review the current reference before running again.",
          );
          void prepared.refetch();
        } else if (error.code === "stronger_reference_required") {
          setFailure("This rule needs stronger independent evidence.");
        } else {
          setFailure(error.message);
        }
      } else {
        setFailure(
          "The registration status is unknown. Retry the same submission to recover it.",
        );
      }
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  function run(reference?: ReferenceApproval) {
    if (!prepared.data || busy || retry || staleDraft || prepared.isError)
      return;
    const expected = prepared.data.current?.input ?? null;
    void submit({
      rule: rule.rule,
      subject,
      expected_input: expected,
      request_id: crypto.randomUUID(),
      ...(reference === undefined
        ? {}
        : {
            reference,
            confirm_applicability: true,
            ...(expected === null ? {} : { replace_existing: true }),
          }),
    });
  }

  const currentRegistration = prepared.data?.registration;
  const latest =
    result?.id === currentRegistration?.id &&
    result?.input?.revision === currentRegistration?.input?.revision
      ? currentRegistration
      : (result ?? currentRegistration);
  return (
    <>
      {prepared.isPending && (
        <Loading>Checking reference and permissions…</Loading>
      )}
      {prepared.isError && <ReadError error={prepared.error} />}
      {failure && (
        <p role="alert" className="text-danger">
          {failure}
        </p>
      )}
      {retry && (
        <button
          type="button"
          className="button quiet self-start"
          disabled={busy}
          onClick={() => {
            void submit(retry);
          }}
        >
          Retry same submission
        </button>
      )}
      {latest && (
        <section className="detail-stack" aria-label="Check status">
          {latest.status === "pending" && (
            <>
              <p role="status">Registered. Awaiting independent review.</p>
              <button
                type="button"
                className="button quiet self-start"
                disabled={prepared.isFetching}
                onClick={() => {
                  void prepared.refetch();
                }}
              >
                Refresh check status
              </button>
            </>
          )}
          {latest.job_id && latest.status === "pending" && (
            <details>
              <summary>Review job</summary>
              <code className="wrap-anywhere">{latest.job_id}</code>
            </details>
          )}
          {latest.check_id && (
            <EvidenceLink reference={{ kind: "check", id: latest.check_id }}>
              Open check result
            </EvidenceLink>
          )}
        </section>
      )}
      {staleDraft && (
        <div className="detail-stack">
          <p role="alert">
            The approved reference changed while you were editing.
          </p>
          <button
            type="button"
            className="button quiet self-start"
            onClick={() => {
              setDraftRevision(currentRevision);
              setFailure(undefined);
            }}
          >
            Continue with the displayed reference revision
          </button>
        </div>
      )}
      {prepared.data && !prepared.isError && (
        <CheckActions
          key={result?.input?.revision ?? "initial"}
          preparation={prepared.data}
          busy={busy || retry !== undefined || staleDraft}
          editing={draftRevision !== undefined}
          run={run}
          onDirty={() => {
            setDraftRevision((previous) => previous ?? currentRevision);
            onDirty(true);
          }}
        />
      )}
    </>
  );
}

function CheckActions({
  preparation,
  busy,
  editing,
  run,
  onDirty,
}: {
  preparation: CheckPreparation;
  busy: boolean;
  editing: boolean;
  run: (reference?: ReferenceApproval) => void;
  onDirty: () => void;
}) {
  const [replace, setReplace] = useState(false);
  const hasParameter = preparation.rule.parameter !== null;
  return (
    <>
      {preparation.gaps.map((gap) => (
        <p className="text-muted" key={gap}>
          {gap}
        </p>
      ))}
      {preparation.current && (
        <section className="detail-stack">
          <h3 className="font-semibold">Approved reference</h3>
          <ReferenceSummary reference={preparation.current.reference} />
          {preparation.can_run && !replace && (
            <button
              type="button"
              className="button quiet self-start"
              disabled={busy}
              onClick={() => {
                setReplace(true);
              }}
            >
              Replace reference
            </button>
          )}
        </section>
      )}
      {hasParameter &&
        preparation.can_run &&
        (!preparation.current || replace || editing) && (
          <ReferenceForm
            preparation={preparation}
            busy={busy}
            onDirty={onDirty}
            onSubmit={run}
          />
        )}
      {preparation.can_run ? (
        <button
          type="button"
          className={`button ${hasParameter && !preparation.current ? "quiet" : "primary"} self-start`}
          disabled={busy}
          onClick={() => {
            run();
          }}
        >
          {hasParameter && !preparation.current
            ? "Run without reference"
            : "Run check"}
        </button>
      ) : (
        <p className="text-muted">This rule approval has been replaced.</p>
      )}
    </>
  );
}
