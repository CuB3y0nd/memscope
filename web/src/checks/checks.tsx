import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { ArrowLeft, Plus } from "lucide-react";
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
              setCreating(true);
            }}
          >
            <Plus aria-hidden="true" size={16} /> New check
          </button>
        </div>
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
            {check && (
              <p className="notice" role="status">
                This revision is no longer active. Choose a current check below.
              </p>
            )}
            {queue ? (
              <>
                <Link className="check-back" to="/checks" search={{}}>
                  <ArrowLeft aria-hidden="true" size={15} /> All checks
                </Link>
                <PendingChecks
                  approvals={bindings}
                  showEmpty
                  recording={recording}
                />
              </>
            ) : (
              <div className="check-overview">
                {bindings.length ? (
                  <CheckIndex approvals={bindings} />
                ) : (
                  <section className="surface section-body detail-stack">
                    <h2>No approved checks are available.</h2>
                    <p className="max-w-[60ch] text-muted">
                      Create a check from a preset, or open an observation to
                      start from recorded evidence.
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
                {bindings.length > 0 && (
                  <PendingChecks approvals={bindings} recording={undefined} />
                )}
              </div>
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
    <div className="surface check-index">
      <table aria-label="Approved checks">
        <colgroup>
          <col />
          <col className="check-mode-col" />
        </colgroup>
        <thead className="sr-only">
          <tr>
            <th scope="col">Check</th>
            <th scope="col">Mode</th>
          </tr>
        </thead>
        <tbody>
          {approvals.map((approval) => (
            <tr key={approval.check.id}>
              <th scope="row">
                <Link
                  className="check-index-link record-preview"
                  to="/checks"
                  search={{ check: approval.check }}
                >
                  {approval.name}
                </Link>
                <small className="block text-xs font-normal text-muted first-letter:uppercase">
                  {recordingNames[approval.subject_kind]}
                </small>
              </th>
              <td>
                <span
                  className="finding-stage text-xs"
                  data-stage={approval.mode === "selected" ? undefined : "open"}
                >
                  {approval.mode === "selected" ? "Manual" : "Automatic"}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
