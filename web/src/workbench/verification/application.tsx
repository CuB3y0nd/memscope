import type { RepairApproval } from "../../journal/evidence/experiment";
import { results } from "./checks";

/** The recorded state of one authorized repair, never inferred from copy results. */
export const approvalState: Record<RepairApproval["state"], string> = {
  approved: "Approved, awaiting application",
  expired: "Repair approval expired",
  stale: "Repair approval is out of date",
  applying: "Application started, awaiting a native receipt",
  rejected: "Native preconditions failed before the edit",
  partial: "Only part of the native change is confirmed",
  unknown: "Native commit unconfirmed",
  committed: "Native edit committed, awaiting fresh checks",
  rechecking: "Native edit committed, fresh checks in progress",
  verified: "Repair verified on the target",
  failed: "Fresh checks could not verify the repair",
};

/** Display independent permission, native status and actual post-application outcomes. */
export function RepairApplication({
  approval,
}: {
  approval: RepairApproval | undefined;
}) {
  const expiry = approval && new Date(Number(approval.expires_at) * 1000);
  const recheck = approval?.recheck;
  return (
    <section
      className="grid min-w-0 gap-3 rounded-md border border-rule bg-muted/5 p-4 sm:grid-cols-[minmax(0,1fr)_auto]"
      aria-label="Repair application"
    >
      {approval ? (
        <>
          <div className="min-w-0 space-y-1">
            <p
              className={
                approval.state === "verified"
                  ? "font-semibold text-accent"
                  : "font-semibold"
              }
              role="status"
            >
              {approvalState[approval.state]}
            </p>
            <p className="text-muted wrap-anywhere">
              {approval.target_label}
              {expiry &&
                (approval.state === "approved" ||
                  approval.state === "expired") && (
                  <>
                    {" · "}
                    {approval.state === "expired" ? "Expired" : "Expires"}{" "}
                    <time dateTime={expiry.toISOString()}>
                      {expiry.toLocaleString()}
                    </time>
                  </>
                )}
            </p>
            {(approval.state === "unknown" || approval.state === "partial") && (
              <p className="text-warn">
                Keep the target stopped. Reconcile the native state before any
                further action.
              </p>
            )}
            {approval.state === "applying" && (
              <p className="text-warn">
                Do not repeat the edit while its outcome is unknown.
              </p>
            )}
          </div>
          {recheck && (
            <section
              aria-label="Post-application checks"
              className="min-w-0 space-y-1 text-sm"
            >
              <h4 className="sr-only">Fresh checks after the native edit</h4>
              <dl className="grid gap-y-2 min-[900px]:grid-cols-3 min-[900px]:gap-x-5">
                {(
                  [
                    ["Stored memory", recheck.state],
                    ["Original task", recheck.behavior],
                    ["Normal task", recheck.regression],
                  ] as const
                ).map(([name, outcome]) => (
                  <div
                    className="flex flex-wrap justify-between gap-x-2 min-[900px]:flex-col"
                    key={name}
                  >
                    <dt className="text-muted">{name}</dt>
                    <dd
                      className={
                        outcome === "satisfied"
                          ? "font-medium text-accent"
                          : "font-medium text-warn"
                      }
                    >
                      {results[outcome]}
                    </dd>
                  </div>
                ))}
              </dl>
              <p className="text-sm text-muted">
                {recheck.capture_complete
                  ? "Capture complete for the fresh checks."
                  : "Capture is incomplete. Verification remains open."}
              </p>
            </section>
          )}
        </>
      ) : (
        <div className="min-w-0 space-y-1">
          <p className="text-muted">Waiting for separate repair approval.</p>
          <p className="text-sm text-muted">
            A maintainer must authorize this exact change on a registered,
            stopped test instance.
          </p>
        </div>
      )}
    </section>
  );
}
