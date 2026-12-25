import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { ChevronRight, Plus } from "lucide-react";
import { useState } from "react";
import type { CheckApproval } from "../journal/evidence/check";
import { Loading, ReadError } from "../ui/status";
import { useApprovedChecks } from "./approval";
import { ApprovalDetail } from "./detail";
import { PendingChecks } from "./pending/list";
import { RegisteredCheckEditor } from "./registered/editor";
import { recordingNames } from "./registered/profiles";

/** Browse active checks or open one exact revision and its actions. */
export function Checks() {
  const { check, queue, recording } = useSearch({ from: "/checks" });
  const navigate = useNavigate({ from: "/checks" });
  const [creating, setCreating] = useState(false);
  const approved = useApprovedChecks();
  const bindings = approved.isSuccess ? approved.data : [];
  const selected =
    check &&
    bindings.find(
      ({ check: ref }) =>
        ref.id === check.id && ref.revision === check.revision,
    );

  function finish(approval?: CheckApproval["check"]) {
    setCreating(false);
    void navigate({ search: { check: approval } });
  }

  return (
    <main className="workbench-page">
      <header className="workbench-header">
        <h1>Trigger</h1>
        <button
          type="button"
          className="button primary"
          disabled={!approved.isSuccess}
          onClick={() => {
            setCreating(true);
          }}
        >
          <Plus aria-hidden="true" size={16} /> New check
        </button>
      </header>
      <div className="workbench-body checks-page">
        {approved.isPending && <Loading>Loading approved checks…</Loading>}
        {approved.isError && <ReadError error={approved.error} />}
        {approved.isSuccess && selected && (
          <ApprovalDetail
            key={`${selected.check.id}/${selected.check.revision}`}
            binding={selected}
            saved={finish}
            disabled={() => {
              finish();
            }}
          />
        )}
        {approved.isSuccess && !selected && (
          <>
            <nav aria-label="Trigger views" className="check-views">
              <Link
                to="/checks"
                search={{}}
                activeOptions={{ exact: true, includeSearch: true }}
                aria-current={queue ? undefined : "page"}
              >
                Approved checks
              </Link>
              <Link
                to="/checks"
                search={{ queue: true }}
                activeOptions={{ exact: true, includeSearch: true }}
                aria-current={queue && !recording ? "page" : undefined}
              >
                {recording ? "All outstanding checks" : "Outstanding checks"}
              </Link>
            </nav>
            {check && (
              <p className="notice" role="status">
                This revision is no longer active. Choose a current check below.
              </p>
            )}
            {queue ? (
              <PendingChecks approvals={bindings} recording={recording} />
            ) : bindings.length ? (
              <CheckIndex approvals={bindings} />
            ) : (
              <section className="surface section-body detail-stack">
                <h2>No approved checks yet</h2>
                <p className="max-w-[60ch] text-muted">
                  Start with a preset or create a check from a recording.
                </p>
                <Link
                  className="evidence-link self-start"
                  to="/traces"
                  search={{ trace: "memory" }}
                >
                  Browse activity
                </Link>
              </section>
            )}
          </>
        )}
        {creating && approved.isSuccess && (
          <RegisteredCheckEditor
            close={() => {
              setCreating(false);
            }}
            saved={finish}
          />
        )}
      </div>
    </main>
  );
}

function CheckIndex({ approvals }: { approvals: CheckApproval[] }) {
  return (
    <ul className="surface check-index" aria-label="Approved checks">
      {approvals.map((approval) => (
        <li key={approval.check.id}>
          <Link
            className="check-index-link"
            to="/checks"
            search={{ check: approval.check }}
          >
            <span className="min-w-0">
              <span className="block font-semibold wrap-anywhere">
                {approval.name}
              </span>
              <span className="block text-xs text-muted first-letter:uppercase">
                {recordingNames[approval.subject_kind]}
              </span>
            </span>
            <span className="check-mode" data-mode={approval.mode}>
              {approval.mode === "selected" ? "Manual" : "Automatic"}
            </span>
            <ChevronRight aria-hidden="true" size={16} />
          </Link>
        </li>
      ))}
    </ul>
  );
}
