import type { RepairApproval } from "../../journal/evidence/experiment";
import { results } from "./checks";
import { repairStages } from "./repair-state";

/** Show the recorded repair state and the checks run after the actual write. */
export function RepairApplication({
  approval,
  changeCount = 1,
  context = false,
}: {
  approval: RepairApproval;
  changeCount?: number;
  context?: boolean;
}) {
  const stage = repairStages[approval.state];
  const expiry = new Date(Number(approval.expires_at) * 1000);
  const recheck = approval.recheck;
  return (
    <section
      className="surface repair-application"
      aria-label="Repair application"
    >
      <header>
        <div>
          <h3 className="finding-stage" data-stage={stage.group} role="status">
            {stage.label}
          </h3>
          {stage.message && <p>{stage.message}</p>}
        </div>
        {(approval.state === "approved" || approval.state === "expired") && (
          <p>
            {approval.state === "expired" ? "Expired" : "Expires"}{" "}
            <time dateTime={expiry.toISOString()}>
              {expiry.toLocaleString(undefined, {
                dateStyle: "medium",
                timeStyle: "short",
              })}
            </time>
          </p>
        )}
      </header>
      {recheck && (
        <section
          aria-label="Post-application checks"
          className="repair-recheck"
        >
          <dl>
            {(
              [
                [
                  context
                    ? "Memory context"
                    : changeCount > 1
                      ? "Stored memories"
                      : "Stored memory",
                  recheck.state,
                ],
                ["Affected task", recheck.behavior],
                [
                  context ? "Repair confirmation" : "Normal task",
                  recheck.regression,
                ],
              ] as const
            ).map(([name, outcome]) => (
              <div key={name}>
                <dt>{name}</dt>
                <dd className="check-outcome" data-outcome={outcome}>
                  {results[outcome]}
                </dd>
              </div>
            ))}
          </dl>
          {recheck.state_scope_invalid && (
            <p className="text-warn">
              The fresh memory review did not cite evidence within its approved
              scope.
            </p>
          )}
          {!recheck.capture_complete && (
            <p className="text-warn">
              Some evidence is missing from the recheck.
            </p>
          )}
        </section>
      )}
    </section>
  );
}
