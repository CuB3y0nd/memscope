import type { DemoApproval } from "../../journal/evidence/experiment";
import { results } from "./checks";

/** The recorded state of one authorized demo application, never inferred from copy results. */
export const approvalState: Record<DemoApproval["state"], string> = {
  approved: "Approved for the demo, awaiting application",
  expired: "Demo approval expired",
  stale: "Demo approval is out of date",
  applying: "Application started, awaiting a native receipt",
  rejected: "Native preconditions failed before the edit",
  partial: "Only part of the native change is confirmed",
  unknown: "Native commit unconfirmed",
  committed: "Native edit committed, awaiting fresh checks",
  rechecking: "Native edit committed, fresh checks in progress",
  verified: "Repair verified on the demo",
  failed: "Fresh checks could not verify the repair",
};

/** Display independent permission, native status and actual post-application outcomes. */
export function DemoApplication({
  approval,
}: {
  approval: DemoApproval | undefined;
}) {
  const expiry = approval && new Date(Number(approval.expires_at) * 1000);
  const recheck = approval?.recheck;
  return (
    <section className="comparison-tasks" aria-label="Demo application">
      <h3>Demo application</h3>
      {approval ? (
        <>
          <div className="space-y-1">
            <p className="font-semibold" role="status">
              {approvalState[approval.state]}
            </p>
            <p className="text-muted wrap-anywhere">
              {approval.demo}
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
                Keep the demo stopped. Reconcile the native state before any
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
            <section aria-label="Post-application checks" className="space-y-2">
              <h4>Fresh checks after the native edit</h4>
              <dl className="max-w-md divide-y divide-rule">
                {(
                  [
                    ["Stored memory", recheck.state],
                    ["Original task", recheck.behavior],
                    ["Normal task", recheck.regression],
                  ] as const
                ).map(([name, outcome]) => (
                  <div
                    className="flex flex-wrap justify-between gap-2 py-1"
                    key={name}
                  >
                    <dt>{name}</dt>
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
        <div className="space-y-1">
          <p className="text-muted">Waiting for separate demo approval.</p>
          <p className="text-sm text-muted">
            A maintainer must authorize this exact change on a registered,
            stopped demo.
          </p>
        </div>
      )}
    </section>
  );
}
