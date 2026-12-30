import { SelectField } from "../../ui/select-field";
import { Play, Plus } from "lucide-react";
import { useState } from "react";
import {
  type CheckApproval,
  type EventRef,
} from "../../journal/evidence/check";
import { ApprovedCheck } from "../explanation";
import { CheckDialog } from "../dialog";
import { RecordingPicker } from "./recordings";
import { RegisteredCheckEditor } from "../registered/editor";
import { useApprovedChecks } from "../approval";

import { PreparedCheck } from "./prepared";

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
        className="button max-w-full self-start text-start whitespace-normal"
        onClick={() => {
          setOpen(choices.length ? "run" : "create");
        }}
      >
        {choices.length ? (
          <Play size={15} className="shrink-0" aria-hidden="true" />
        ) : (
          <Plus size={15} className="shrink-0" aria-hidden="true" />
        )}
        {choices.length ? title : "Create check"}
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
  job,
  close,
}: {
  check: CheckApproval;
  subject: EventRef;
  job: string | undefined;
  close: () => void;
}) {
  return (
    <RunCheckSheet
      title="Review check"
      entry={{ check, recording: subject }}
      choices={[check]}
      created={undefined}
      close={close}
      job={job}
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
  job,
}: {
  title: string;
  entry: Entry;
  choices: CheckApproval[];
  created: CheckApproval["check"] | undefined;
  close: () => void;
  create?: () => void;
  job?: string | undefined;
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
    if (dirty && !window.confirm("Discard your unsaved changes?")) return false;
    setDirty(false);
    return true;
  }
  return (
    <CheckDialog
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
            <SelectField
              label="Check"
              value={check?.check.id ?? ""}
              onValueChange={(id) => {
                if (canLeave())
                  setRequested(
                    choices.find((choice) => choice.check.id === id)?.check,
                  );
              }}
              options={[
                ...(!check
                  ? [
                      {
                        value: "",
                        label: "Choose an approved check",
                        disabled: true,
                      },
                    ]
                  : []),
                ...choices.map((option) => ({
                  value: option.check.id,
                  label: option.name,
                })),
              ]}
            />
          </label>
        ) : (
          check && <h3 className="wrap-anywhere">{check.name}</h3>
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
            key={JSON.stringify([check.check, subject, job])}
            check={check}
            subject={subject}
            job={job}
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
    </CheckDialog>
  );
}
