import type {
  ExperimentCheck,
  ExperimentReport,
} from "../../journal/evidence/experiment";
import { CheckQuestion } from "../../checks/explanation";

/** Human-readable independent outcomes in a comparison or a fresh recheck. */
export const results = {
  satisfied: "Passed",
  violated: "Failed",
  inconclusive: "Could Not Verify",
  not_applicable: "Did Not Apply",
} as const;

/** Display a recorded decision with the role of a reproduced failure in the baseline. */
export function CheckOutcome({
  check,
  original = false,
  label,
}: {
  check: ExperimentCheck | null | undefined;
  original?: boolean;
  label?: string | undefined;
}) {
  const reproduced =
    original && check?.expected === "violated" && check.actual === "violated";
  return (
    <span className="check-outcome" data-outcome={check?.actual ?? "missing"}>
      {label ??
        (reproduced
          ? "Problem Reproduced"
          : check
            ? results[check.actual]
            : "No Result")}
    </span>
  );
}

function CheckArm({
  check,
  original,
  showQuestion,
  label,
}: {
  check: ExperimentCheck | null | undefined;
  original: boolean;
  showQuestion: boolean;
  label?: string | undefined;
}) {
  return (
    <div className="check-arm">
      <dt>{original ? "Original Copy" : "With the Edit"}</dt>
      <dd>
        <CheckOutcome check={check} original={original} label={label} />
        {check && check.actual !== check.expected && (
          <p className="text-sm text-muted">
            Expected: {results[check.expected]}
          </p>
        )}
        {check && showQuestion && (
          <CheckQuestion explanation={check.explanation} />
        )}
        {!!check?.gaps.length && (
          <ul className="list-disc space-y-1 ps-4 text-sm text-muted">
            {[...new Set(check.gaps)].map((gap) => (
              <li key={gap}>{gap}</li>
            ))}
          </ul>
        )}
      </dd>
    </div>
  );
}

function CheckComparison({
  label,
  before,
  after,
  beforeLabel,
}: {
  label: string;
  before: ExperimentCheck | null | undefined;
  after: ExperimentCheck | null | undefined;
  beforeLabel?: string | undefined;
}) {
  const condition = before?.explanation ?? after?.explanation;
  const separate =
    before &&
    after &&
    before.explanation.statement !== after.explanation.statement;
  return (
    <section className="check-comparison" aria-label={label}>
      <div className="min-w-0 space-y-1">
        <h4>{label}</h4>
        {condition && !separate && <CheckQuestion explanation={condition} />}
      </div>
      <dl className="check-arms">
        <CheckArm
          check={before}
          original
          showQuestion={!!separate}
          label={beforeLabel}
        />
        <CheckArm check={after} original={false} showQuestion={!!separate} />
      </dl>
    </section>
  );
}

/** Show the condition and each observed result together, including gaps and mismatches. */
export function ComparisonChecks({
  report,
  context = false,
}: {
  report: ExperimentReport;
  context?: boolean;
}) {
  const { control, treatment, goal } = report;
  return (
    <div
      className="comparison-checks"
      role="group"
      aria-label="Independent Checks"
    >
      <CheckComparison
        label={context ? "Memory Context" : "Stored Memory"}
        before={control?.state}
        after={treatment?.state}
      />
      <CheckComparison
        label="Affected Task"
        before={control?.behavior}
        after={treatment?.behavior}
        beforeLabel={
          report.outcome === "state_correction_verified" && control
            ? "Target Fault Absent"
            : undefined
        }
      />
      {goal === "recovery" && (
        <CheckComparison
          label={context ? "Repair Confirmation" : "Normal Task"}
          before={control?.regression}
          after={treatment?.regression}
        />
      )}
    </div>
  );
}
