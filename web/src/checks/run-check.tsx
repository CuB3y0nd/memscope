import { useQuery } from "@tanstack/react-query";
import { Play } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useCsrf } from "../app/session-context";
import { EvidenceLink } from "../evidence/links";
import { JournalError, readJournal } from "../journal/client";
import {
  checkPreparation,
  checkRegistration,
  type CheckPreparation,
  type CheckApproval,
  type CheckSubmission,
  type EventRef,
  type ReferenceApproval,
} from "../journal/evidence/check";
import { ApprovedCheck } from "./explanation";
import { CheckSheet } from "./sheet";
import { RecordingPicker } from "./recordings";
import { RegisteredCheckEditor } from "./registered/editor";
import { EvidencePreview } from "./preview";
import { OwnerReview } from "./owner-review";
import { Loading, ReadError } from "../ui/status";
import { checkLabel, useApprovedChecks } from "./approval";
import { ReferenceForm, ReferenceSummary } from "./reference";

type Entry =
  | { subject: EventRef; kind: CheckApproval["subject_kind"] }
  | { check: CheckApproval; recording?: EventRef };

const checkActions = {
  task_result: "Check this task result",
  retrieval: "Check this recall",
  state_observed: "Check this snapshot",
  context_use: "Check this model request",
  mutation: "Check this memory write",
};

function supportsCreation(kind: CheckApproval["subject_kind"]) {
  return (
    kind === "mutation" || kind === "task_result" || kind === "state_observed"
  );
}

/** Prepare a check from its actual evidence or from an approved check's details. */
export function RunCheckButton({ entry }: { entry: Entry }) {
  const [open, setOpen] = useState<"run" | "create">();
  const [created, setCreated] = useState<CheckApproval["check"]>();
  const approved = useApprovedChecks("subject" in entry);
  const choices =
    "check" in entry
      ? [entry.check]
      : (approved.isSuccess ? approved.data : []).filter(
          (check) =>
            check.source_id === entry.subject.source_id &&
            check.subject_kind === entry.kind,
        );
  if ("subject" in entry && !approved.isSuccess) return null;
  if (
    choices.length === 0 &&
    "subject" in entry &&
    !supportsCreation(entry.kind)
  )
    return null;
  const close = () => {
    setOpen(undefined);
    setCreated(undefined);
  };
  const title =
    "subject" in entry ? checkActions[entry.kind] : "Test on recorded evidence";
  return (
    <>
      <button
        type="button"
        className="button self-start"
        onClick={() => {
          setOpen(choices.length ? "run" : "create");
        }}
      >
        <Play size={15} aria-hidden="true" />
        {choices.length ? title : "Create a check for this recording"}
      </button>
      {open === "create" && "subject" in entry && (
        <RegisteredCheckEditor
          selection={entry}
          close={close}
          saved={(approval) => {
            setCreated(approval);
            setOpen("run");
          }}
        />
      )}
      {open === "run" && (
        <RunCheckSheet
          title={title}
          entry={entry}
          choices={choices}
          created={created}
          close={close}
          create={() => {
            setOpen("create");
          }}
        />
      )}
    </>
  );
}

/** Reopen an outstanding registration on its authorized observation without resubmitting it. */
export function QueuedCheckSheet({
  check,
  subject,
  close,
}: {
  check: CheckApproval;
  subject: EventRef;
  close: () => void;
}) {
  return (
    <RunCheckSheet
      title="Review check"
      entry={{ check, recording: subject }}
      choices={[check]}
      created={undefined}
      close={close}
    />
  );
}

function RunCheckSheet({
  title,
  entry,
  choices,
  created,
  close,
  create,
}: {
  title: string;
  entry: Entry;
  choices: CheckApproval[];
  created: CheckApproval["check"] | undefined;
  close: () => void;
  create?: () => void;
}) {
  const [dirty, setDirty] = useState(false);
  const [requested, setRequested] = useState(created ?? choices[0]?.check);
  const [recording, setRecording] = useState<EventRef>();
  const check = choices.find(
    (choice) =>
      choice.check.id === requested?.id &&
      choice.check.revision === requested.revision,
  );
  const subject =
    "subject" in entry ? entry.subject : (entry.recording ?? recording);

  function canLeave() {
    if (dirty && !window.confirm("Discard the unsent reference?")) return false;
    setDirty(false);
    return true;
  }
  return (
    <CheckSheet
      title={title}
      closeLabel="Close Run check"
      close={() => {
        if (canLeave()) close();
      }}
    >
      <div className="detail-stack p-5">
        {choices.length > 1 ? (
          <label className="field">
            Check
            <select
              value={check?.check.id ?? ""}
              onChange={(event) => {
                const id = event.currentTarget.value;
                if (canLeave())
                  setRequested(
                    choices.find((choice) => choice.check.id === id)?.check,
                  );
              }}
            >
              {!check && (
                <option value="" disabled>
                  Choose an approved check
                </option>
              )}
              {choices.map((option) => (
                <option key={option.check.id} value={option.check.id}>
                  {checkLabel(option.name)}
                </option>
              ))}
            </select>
          </label>
        ) : (
          check && <h3 className="wrap-anywhere">{checkLabel(check.name)}</h3>
        )}
        {!check && (
          <p role="alert">
            This approval is no longer active. Reopen the recording to choose a
            current check.
          </p>
        )}
        {check && <ApprovedCheck check={check.check} />}
        {"check" in entry && !entry.recording && check && (
          <RecordingPicker
            source={check.source_id}
            kind={check.subject_kind}
            selected={recording}
            select={(next) => {
              if (!canLeave()) return false;
              setRecording(next);
              return true;
            }}
          />
        )}
        {check && subject && (
          <PreparedCheck
            key={JSON.stringify([check.check, subject])}
            check={check}
            subject={subject}
            onDirty={setDirty}
          />
        )}
        {create && "subject" in entry && supportsCreation(entry.kind) && (
          <button
            type="button"
            className="button quiet"
            onClick={() => {
              if (canLeave()) create();
            }}
          >
            Create another check
          </button>
        )}
      </div>
    </CheckSheet>
  );
}

function PreparedCheck({
  check,
  subject,
  onDirty,
}: {
  check: CheckApproval;
  subject: EventRef;
  onDirty: (dirty: boolean) => void;
}) {
  const csrf = useCsrf();
  const active = useRef<AbortController>(null);
  const [retry, setRetry] = useState<CheckSubmission>();
  const [busy, setBusy] = useState(false);
  const [formKey, setFormKey] = useState("initial");
  const [draftRevision, setDraftRevision] = useState<string>();
  const [failure, setFailure] = useState<string>();
  const prepared = useQuery({
    queryKey: ["prepare-check", check.check, subject],
    queryFn: ({ signal }) =>
      readJournal(
        "checks/prepare",
        checkPreparation,
        signal,
        {
          check: check.check,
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
      setFormKey(registered.input?.revision ?? registered.id);
      setDraftRevision(undefined);
      onDirty(false);
      await prepared.refetch();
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
          setFailure("This check needs stronger independent evidence.");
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
      check: check.check,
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

  if (prepared.isError) return <ReadError error={prepared.error} />;
  const latest = prepared.data?.registration;
  return (
    <>
      {prepared.isPending && (
        <Loading>Checking reference and permissions…</Loading>
      )}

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
            <p role="status">Registered. Awaiting independent review.</p>
          )}
          {latest.job_id && latest.status === "pending" && (
            <OwnerReview key={latest.job_id} job={latest.job_id} />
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
      {prepared.isSuccess && (
        <CheckActions
          key={formKey}
          preparation={prepared.data}
          busy={busy || retry !== undefined || staleDraft}
          pending={latest?.status === "pending"}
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
  pending,
  editing,
  run,
  onDirty,
}: {
  preparation: CheckPreparation;
  busy: boolean;
  pending: boolean;
  editing: boolean;
  run: (reference?: ReferenceApproval) => void;
  onDirty: () => void;
}) {
  const [replace, setReplace] = useState(false);
  const requiresReference = preparation.check.requires_reference;
  return (
    <>
      <EvidencePreview preview={preparation.preview} />
      {preparation.gaps
        .filter((gap) => !preparation.preview.gaps.includes(gap))
        .map((gap) => (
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
      {requiresReference &&
        preparation.can_run &&
        (!preparation.current || replace || editing) && (
          <ReferenceForm
            preparation={preparation}
            busy={busy}
            onDirty={onDirty}
            onSubmit={run}
          />
        )}
      {preparation.can_run && !pending && !editing && !replace && (
        <button
          type="button"
          className={`button ${requiresReference && !preparation.current ? "quiet" : "primary"} self-start`}
          disabled={busy}
          onClick={() => {
            run();
          }}
        >
          {requiresReference && !preparation.current
            ? "Run without reference"
            : "Run check"}
        </button>
      )}
      {!preparation.can_run && (
        <p className="text-muted">This check approval has been replaced.</p>
      )}
    </>
  );
}
