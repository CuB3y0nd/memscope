import { Disclosure } from "../../ui/disclosure";
import type { ExperimentReport } from "../../journal/evidence/experiment";
import { RepairApplication } from "./application";
import { ComparisonChecks } from "./checks";

/** Decision published for a single isolated comparison. */
export const outcomes = {
  passed: "The required comparison checks passed",
  control_not_reproduced: "The original copy did not reproduce the problem",
  not_met: "The proposed change did not pass verification",
  inconclusive: "There is not enough evidence to verify this change",
} as const;

function CaptureLimits({
  control,
  treatment,
}: Pick<ExperimentReport, "control" | "treatment">) {
  const original = control?.capture_gaps ?? [];
  const changed = treatment?.capture_gaps ?? [];
  const shared =
    original.length === changed.length &&
    original.every((gap, index) => gap === changed[index]);
  const groups = (
    shared
      ? [{ label: "Both copies", gaps: original }]
      : [
          { label: "Original copy", gaps: original },
          { label: "Copy with proposed change", gaps: changed },
        ]
  ).filter(({ gaps }) => gaps.length > 0);
  if (!groups.length) return null;
  return (
    <section className="comparison-limit" aria-label="Evidence gaps">
      <h4>Evidence still needed</h4>
      <ul className="detail-stack">
        {groups.map(({ label, gaps }) => (
          <li key={label}>
            <p>
              <strong>{label}</strong> · {gaps[0]}
            </p>
            {gaps.length > 1 && (
              <Disclosure
                className="mt-2"
                triggerClassName="text-accent"
                label="See other evidence gaps"
              >
                <ul className="list-disc pl-5">
                  {gaps.slice(1).map((gap, index) => (
                    <li key={index}>{gap}</li>
                  ))}
                </ul>
              </Disclosure>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Compare the same checks and scope across independently restored copies. */
export function Comparison({
  report,
  writeRecovery,
}: {
  report: ExperimentReport;
  writeRecovery: boolean;
}) {
  const { control, treatment } = report;
  const verification = `comparison-${report.reference.id}-${report.reference.revision}`;
  const recovered =
    writeRecovery && report.goal === "recovery" && report.outcome === "passed";
  return (
    <article className="comparison" id={verification}>
      <h3>
        {recovered
          ? "Changing one memory corrected the answer on the isolated copies"
          : outcomes[report.outcome]}
      </h3>
      {recovered && (
        <>
          <p className="text-muted">The normal task passed in both copies.</p>
          <p className="text-muted">
            This publication includes the check results only.
          </p>
        </>
      )}
      <CaptureLimits control={control} treatment={treatment} />
      <ComparisonChecks report={report} />
      {report.repair_approval && (
        <RepairApplication approval={report.repair_approval} />
      )}
    </article>
  );
}
