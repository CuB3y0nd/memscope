import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useCsrf } from "../../app/session-context";
import { EvidenceLink } from "../../evidence/links";
import { JournalError, readJournal } from "../../journal/client";
import {
  checkPreparation,
  checkRegistration,
  type CheckPreparation,
  type CheckApproval,
  type CheckSubmission,
  type EventRef,
  type ReferenceApproval,
} from "../../journal/evidence/check";
import { EvidencePreview } from "../preview";
import { ReviewedCheck } from "../review/receipt";
import { WriteReview } from "../review/write-review";
import { Loading, ReadError } from "../../ui/status";
import { ReferenceForm, ReferenceSummary } from "./reference";

/** Bind a selected observation to the precise review input before admission. */
export function PreparedCheck({
  check,
  subject,
  job,
  onDirty,
}: {
  check: CheckApproval;
  subject: EventRef;
  job: string | undefined;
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
    queryKey: ["prepare-check", check.check, subject, job],
    queryFn: ({ signal }) =>
      readJournal(
        "checks/prepare",
        checkPreparation,
        signal,
        {
          check: check.check,
          subject,
          ...(job ? { job_id: job } : {}),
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
  if (prepared.data?.review && latest?.job_id && latest.status === "pending") {
    return (
      <WriteReview
        key={latest.job_id}
        offer={prepared.data.review}
        preview={prepared.data.preview}
        job={latest.job_id}
        onDirty={onDirty}
      />
    );
  }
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
          {latest.check_id &&
            (check.subject_kind === "mutation" ? (
              <ReviewedCheck subject={subject} id={latest.check_id} />
            ) : (
              <EvidenceLink reference={{ kind: "check", id: latest.check_id }}>
                Open check result
              </EvidenceLink>
            ))}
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
  const requiresReference = preparation.check.requires_reference;
  return (
    <>
      <EvidencePreview
        preview={preparation.preview}
        showRequestCount={
          preparation.can_run &&
          preparation.registration?.status !== "evaluated"
        }
        sourceCheck={preparation.preview.evidence.some(
          ({ role }) => role === "Stored memory",
        )}
      />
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
      {preparation.can_run &&
        preparation.registration?.status !== "pending" &&
        !editing &&
        !replace && (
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
              : preparation.registration
                ? "Check again"
                : "Run check"}
          </button>
        )}
      {!preparation.can_run && (
        <p className="text-muted">This check is read-only.</p>
      )}
    </>
  );
}
