import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { useState } from "react";
import { investigationEvidenceLabels } from "../workbench/findings/investigation-labels";
import type { CheckApproval } from "../journal/evidence/check";
import { Loading, ReadError } from "../ui/status";
import { checkLabel, useApprovedChecks } from "./approval";
import { CheckQuestion, useCheckDefinition } from "./explanation";
import {
  profileEvidence,
  sourceName,
  triggerLabel,
} from "./registered/profiles";
import { RegisteredCheckEditor } from "./registered/editor";
import { investigationTriggerLabels } from "./registered/settings";
import { PendingChecks } from "./pending/list";
import { RunCheckButton } from "./run/selection";

/** Review approved checks and choose one to test against a recorded observation. */
export function Checks() {
  const { check, queue, recording } = useSearch({ from: "/checks" });
  const navigate = useNavigate({ from: "/checks" });
  const [editing, setEditing] = useState<"create" | CheckApproval["check"]>();
  const approved = useApprovedChecks();
  const bindings = approved.isSuccess ? approved.data : [];
  const selected = check
    ? bindings.find(
        ({ check: ref }) =>
          ref.id === check.id && ref.revision === check.revision,
      )
    : bindings[0];

  function finish(approval?: CheckApproval["check"]) {
    setEditing(undefined);
    void navigate({ search: { check: approval } });
  }
  return (
    <main className="workbench-page">
      <header className="workbench-header">
        <h1>Trigger</h1>
        <div className="flex flex-wrap items-center gap-3">
          <Link
            to="/settings"
            hash="operations-title"
            className="evidence-link"
          >
            Usage and limits
          </Link>
          <button
            type="button"
            className="button primary"
            disabled={!approved.isSuccess}
            onClick={() => {
              setEditing("create");
            }}
          >
            New check
          </button>
        </div>
      </header>
      <div className="workbench-body checks-page">
        {editing === "create" && approved.isSuccess && (
          <RegisteredCheckEditor
            close={() => {
              setEditing(undefined);
            }}
            saved={finish}
          />
        )}
        {approved.isSuccess && (bindings.length > 0 || queue) && (
          <PendingChecks
            approvals={bindings}
            expanded={queue === true}
            recording={queue ? recording : undefined}
          />
        )}
        {approved.isPending && <Loading>Loading approved checks…</Loading>}
        {approved.isError && <ReadError error={approved.error} />}
        {approved.isSuccess && bindings.length === 0 && (
          <section className="mt-5 max-w-[66ch] space-y-2">
            <h2>No approved checks are available.</h2>
            <p className="text-muted">
              Start from a preset or open a recording to check it against its
              source. You can preview the evidence before approving a question.
            </p>
            <Link
              className="evidence-link"
              to="/traces"
              search={{ trace: "memory" }}
            >
              Browse activity
            </Link>
          </section>
        )}
        {bindings.length > 0 && (
          <div className="checks-layout">
            <nav className="surface" aria-labelledby="approved-checks">
              <div className="section-head">
                <h2 id="approved-checks">Approved checks</h2>
              </div>
              <ul className="divide-y divide-rule">
                {bindings.map((binding) => (
                  <li key={binding.check.id}>
                    <Link
                      className="check-selector"
                      to="/checks"
                      search={{ check: binding.check }}
                      data-selected={binding === selected}
                      aria-current={binding === selected ? "true" : undefined}
                    >
                      {checkLabel(binding.name)}
                    </Link>
                  </li>
                ))}
              </ul>
            </nav>
            {selected ? (
              <ApprovalDetail
                key={selected.check.id + "/" + selected.check.revision}
                binding={selected}
                editing={
                  editing !== "create" &&
                  editing?.id === selected.check.id &&
                  editing.revision === selected.check.revision
                }
                edit={() => {
                  setEditing(selected.check);
                }}
                close={() => {
                  setEditing(undefined);
                }}
                finish={finish}
              />
            ) : (
              <p className="text-muted">
                This revision is no longer active. Choose an approved check to
                continue.
              </p>
            )}
          </div>
        )}
      </div>
    </main>
  );
}

function ApprovalDetail({
  binding,
  editing,
  edit,
  close,
  finish,
}: {
  binding: CheckApproval;
  editing: boolean;
  edit: () => void;
  close: () => void;
  finish: (approval?: CheckApproval["check"]) => void;
}) {
  const definition = useCheckDefinition(binding.check);
  const approved = definition.isSuccess ? definition.data : undefined;
  const investigation =
    approved?.preset === "source_fidelity" ? approved.investigation : undefined;
  const editable =
    approved &&
    approved.preset !== "recall_coverage" &&
    approved.preset !== "context_coverage";
  return (
    <article className="surface min-w-0" aria-labelledby="check-title">
      <div className="section-head">
        <h2 id="check-title" className="wrap-anywhere">
          {checkLabel(binding.name)}
        </h2>
        {editable && (
          <button type="button" className="button quiet" onClick={edit}>
            Edit check
          </button>
        )}
      </div>
      {editing && editable && (
        <RegisteredCheckEditor
          existing={{ binding, definition: approved }}
          close={close}
          saved={finish}
          disabled={() => {
            finish();
          }}
        />
      )}
      <div className="section-body detail-stack">
        {definition.isPending && <Loading>Reading approved question…</Loading>}
        {definition.isError && <ReadError error={definition.error} />}
        {approved && (
          <>
            <section aria-labelledby="check-question">
              <h3 id="check-question">Check question</h3>
              <CheckQuestion explanation={approved} />
            </section>
            <section aria-labelledby="check-source">
              <h3 id="check-source">{sourceName(binding.subject_kind)}</h3>
              <p className="max-w-[72ch]">{profileEvidence[approved.preset]}</p>
              {binding.requires_reference && (
                <p className="mt-2 text-sm text-muted">
                  {approved.attestation_allowed
                    ? "You can approve an independent statement or a source excerpt."
                    : "Provide an approved source excerpt or reuse an approved reference."}
                  {approved.empty_reference_allowed &&
                    " An explicitly empty reference is allowed."}
                </p>
              )}
            </section>
            <section aria-labelledby="check-triggers">
              <h3 id="check-triggers">Triggers</h3>
              <dl className="grid gap-3 text-sm sm:grid-cols-2">
                <div>
                  <dt className="text-muted">Queue a check</dt>
                  <dd className="font-medium">
                    {triggerLabel(binding.mode, binding.subject_kind)}
                  </dd>
                </div>
                {investigation && (
                  <div>
                    <dt className="text-muted">Prepare an investigation</dt>
                    <dd className="font-medium">
                      {investigationTriggerLabels[investigation.trigger]}
                    </dd>
                  </div>
                )}
              </dl>
            </section>
            {investigation && (
              <section aria-labelledby="analyst-settings">
                <h3 id="analyst-settings">Analyst investigation</h3>
                <p className="whitespace-pre-wrap wrap-anywhere">
                  {investigation.question ??
                    "Use the default investigation question."}
                </p>
                <p className="mt-2 text-sm text-muted">Initial evidence</p>
                <p>
                  {investigation.initial_evidence
                    .map((kind) => investigationEvidenceLabels[kind])
                    .join(", ") || "Question and finding link only"}
                </p>
              </section>
            )}
            <RunCheckButton entry={{ check: binding }} />
          </>
        )}
      </div>
    </article>
  );
}
