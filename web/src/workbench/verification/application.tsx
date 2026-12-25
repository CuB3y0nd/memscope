import type { RepairApproval } from "../../journal/evidence/experiment";
import { results } from "./checks";
import { repairStages } from "./repair-state";

/** Show the recorded repair state and the checks run after the actual write. */
export function RepairApplication({ approval }: { approval: RepairApproval }) {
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
                ["Stored memory", recheck.state],
                ["Affected task", recheck.behavior],
                ["Normal task", recheck.regression],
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
