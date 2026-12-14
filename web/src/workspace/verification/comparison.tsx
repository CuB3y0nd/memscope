import type { ExperimentReport } from "../../journal/evidence/experiment";

type Arm = NonNullable<ExperimentReport["control"]>;
type Check = Arm["state"];

const decisions = {
  satisfied: "Satisfied",
  violated: "Violated",
  inconclusive: "Inconclusive",
  not_applicable: "Not applicable",
} as const;

const results = {
  passed: "Met the comparison plan",
  control_not_reproduced: "Control did not reproduce the fault",
  not_met: "Comparison did not meet the plan",
  inconclusive: "Comparison inconclusive",
} as const;

function CheckSummary({ check }: { check: Check | undefined }) {
  if (!check) return <p className="text-muted">No result recorded</p>;
  return (
    <details>
      <summary className="cursor-pointer">
        <span className="font-medium">{decisions[check.actual]}</span>
        <span className="text-muted">
          {" "}
          · Required {decisions[check.expected].toLowerCase()}
        </span>
      </summary>
      <p className="mt-1 wrap-anywhere">{check.rule_name}</p>
      <dl className="details">
        <div>
          <dt>Check</dt>
          <dd>{check.check_id}</dd>
        </div>
        <div>
          <dt>Arm position</dt>
          <dd>{check.through}</dd>
        </div>
        <div>
          <dt>Rule revision</dt>
          <dd>
            {check.rule.id} / {check.rule.revision}
          </dd>
        </div>
      </dl>
      {check.gaps.length > 0 && (
        <ul className="list-disc space-y-1 pl-4">
          {check.gaps.map((gap) => (
            <li key={gap}>{gap}</li>
          ))}
        </ul>
      )}
    </details>
  );
}

function CaptureSummary({ arm }: { arm: Arm | null }) {
  if (!arm) return <p className="text-muted">No arm evidence recorded</p>;
  return arm.capture_gaps.length === 0 ? (
    <p>Capture reconciled</p>
  ) : (
    <details>
      <summary className="cursor-pointer font-medium">
        Capture unresolved
      </summary>
      <ul className="mt-1 list-disc space-y-1 pl-4">
        {arm.capture_gaps.map((gap) => (
          <li key={gap}>{gap}</li>
        ))}
      </ul>
    </details>
  );
}

/** Align the retained independent checks for the same plan and its two arms. */
export function Comparison({ report }: { report: ExperimentReport }) {
  const { control, treatment } = report;
  const slots = [
    ["Native state", "state"],
    ["Task behavior", "behavior"],
    ...(report.goal === "recovery"
      ? ([["Normal regression", "regression"]] as const)
      : []),
  ] as const;

  return (
    <article className="surface min-w-0 space-y-3 p-4">
      <h3 className="text-lg font-semibold">{results[report.outcome]}</h3>
      <p className="text-muted">
        {report.goal === "recovery"
          ? "Checks fault reproduction, recovery, and normal behavior."
          : "Checks the state correction and normal behavior in both copies."}
      </p>
      <div
        className="table-scroll"
        role="region"
        aria-label="Comparison checks"
        tabIndex={0}
      >
        <table className="evidence-table table-fixed min-w-[27rem] text-sm">
          <thead>
            <tr>
              <th scope="col" className="w-1/4">
                Required check
              </th>
              <th scope="col">Control</th>
              <th scope="col">Treatment</th>
            </tr>
          </thead>
          <tbody className="align-top">
            {slots.map(([label, field]) => (
              <tr key={field}>
                <th scope="row">{label}</th>
                <td>
                  <CheckSummary check={control?.[field] ?? undefined} />
                </td>
                <td>
                  <CheckSummary check={treatment?.[field] ?? undefined} />
                </td>
              </tr>
            ))}
            <tr>
              <th scope="row">Capture</th>
              <td>
                <CaptureSummary arm={control} />
              </td>
              <td>
                <CaptureSummary arm={treatment} />
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <details>
        <summary className="cursor-pointer text-muted">
          Comparison reference
        </summary>
        <p className="mono mt-1 wrap-anywhere">
          {report.reference.id} / {report.reference.revision}
        </p>
        <p className="text-muted">
          Arm references are local to their isolated Journals.
        </p>
      </details>
    </article>
  );
}
