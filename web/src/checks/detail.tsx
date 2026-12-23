import { Link } from "@tanstack/react-router";
import { ArrowLeft } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { CheckApproval } from "../journal/evidence/check";
import { Loading, ReadError } from "../ui/status";
import { investigationEvidenceLabels } from "../workbench/findings/investigation-labels";
import { checkLabel } from "./approval";
import { CheckQuestion, useCheckDefinition } from "./explanation";
import { RegisteredCheckEditor } from "./registered/editor";
import type { OnApproval } from "./registered/form";
import {
  profileEvidence,
  sourceName,
  triggerLabel,
} from "./registered/profiles";
import { investigationTriggerLabels } from "./registered/settings";
import { RunCheckButton } from "./run/selection";

/** Show the active question, timing, and evidence for one selected check. */
export function ApprovalDetail({
  binding,
  saved,
  disabled,
}: {
  binding: CheckApproval;
  saved: OnApproval;
  disabled: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const definition = useCheckDefinition(binding.check);
  const approved = definition.isSuccess ? definition.data : undefined;
  const investigation =
    approved?.preset === "source_fidelity" ? approved.investigation : undefined;
  const editable =
    approved &&
    approved.preset !== "recall_coverage" &&
    approved.preset !== "context_coverage";
  useEffect(() => {
    heading.current?.focus();
  }, []);

  return (
    <>
      <Link className="check-back" to="/checks" search={{}}>
        <ArrowLeft aria-hidden="true" size={15} /> All checks
      </Link>
      <article className="surface check-detail" aria-labelledby="check-title">
        <header className="section-head">
          <h2
            id="check-title"
            ref={heading}
            tabIndex={-1}
            className="text-lg wrap-anywhere"
          >
            {checkLabel(binding.name)}
          </h2>
          {approved && (
            <div className="flex flex-wrap items-center gap-2">
              {editable && (
                <button
                  type="button"
                  className="button"
                  onClick={() => {
                    setEditing(true);
                  }}
                >
                  Edit check
                </button>
              )}
              <RunCheckButton entry={{ check: binding }} />
            </div>
          )}
        </header>
        {definition.isPending && (
          <div className="section-body">
            <Loading>Reading approved question…</Loading>
          </div>
        )}
        {definition.isError && (
          <div className="section-body">
            <ReadError error={definition.error} />
          </div>
        )}
        {approved && (
          <div className="check-detail-layout">
            <div>
              <section
                className="check-detail-question"
                aria-labelledby="check-question"
              >
                <h3 id="check-question">Check question</h3>
                <CheckQuestion explanation={approved} />
              </section>
              <section aria-labelledby="check-source">
                <h3 id="check-source">{sourceName(binding.subject_kind)}</h3>
                <p className="max-w-[64ch]">
                  {profileEvidence[approved.preset]}
                </p>
                {binding.requires_reference && (
                  <p className="mt-2 max-w-[64ch] text-muted">
                    {approved.attestation_allowed
                      ? "You can approve an independent statement or a source excerpt."
                      : "Provide an approved source excerpt or reuse an approved reference."}
                    {approved.empty_reference_allowed &&
                      " An explicitly empty reference is allowed."}
                  </p>
                )}
              </section>
            </div>
            <div className="check-detail-settings">
              <section aria-labelledby="check-triggers">
                <h3 id="check-triggers">Triggers</h3>
                <dl className="space-y-3">
                  <div>
                    <dt className="text-muted">Queue a check</dt>
                    <dd>{triggerLabel(binding.mode, binding.subject_kind)}</dd>
                  </div>
                  {investigation && (
                    <div>
                      <dt className="text-muted">Prepare an investigation</dt>
                      <dd>
                        {investigationTriggerLabels[investigation.trigger]}
                      </dd>
                    </div>
                  )}
                </dl>
              </section>
              {investigation && (
                <section aria-labelledby="analyst-settings">
                  <h3 id="analyst-settings">Analyst investigation</h3>
                  <dl>
                    <dt className="text-muted">Initial evidence</dt>
                    <dd>
                      {investigation.initial_evidence
                        .map((kind) => investigationEvidenceLabels[kind])
                        .join(", ") || "No optional evidence selected"}
                    </dd>
                  </dl>
                  <p className="max-w-[72ch] whitespace-pre-wrap wrap-anywhere">
                    {investigation.question ??
                      "Use the default investigation question."}
                  </p>
                </section>
              )}
            </div>
          </div>
        )}
      </article>
      {editing && editable && (
        <RegisteredCheckEditor
          existing={{ binding, definition: approved }}
          close={() => {
            setEditing(false);
          }}
          saved={saved}
          disabled={disabled}
        />
      )}
    </>
  );
}
