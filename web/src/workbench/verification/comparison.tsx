import type {
  ExperimentCheck,
  ExperimentReport,
} from "../../journal/evidence/experiment";
import { ruleLabel } from "../../rules/approval";
import { RuleConditions } from "../../rules/explanation";
import { Unknown } from "../../ui/status";

const decisions = {
  satisfied: "Met the rule",
  violated: "Violated the rule",
  inconclusive: "Could not determine the result",
  not_applicable: "The rule did not apply",
} as const;

const outcomes = {
  passed: "The required comparison checks passed",
  control_not_reproduced: "The original copy did not reproduce the problem",
  not_met: "The proposed change did not pass verification",
  inconclusive: "There is not enough evidence to verify this change",
} as const;

const taskOutcomes = {
  completed: "The task completed.",
  failed: "The task ended with a failure.",
  cancelled: "The task was cancelled.",
} as const;

function ArmDecision({ check }: { check: ExperimentCheck | undefined }) {
  if (!check) return <Unknown>No result was retained for this copy.</Unknown>;
  const reproduced =
    check.expected === "violated" && check.actual === "violated";
  return (
    <>
      <p className="font-semibold">
        {reproduced ? "Problem reproduced" : decisions[check.actual]}
      </p>
      <p className="text-muted">
        {check.observed.kind === "memory_snapshot"
          ? `Recorded memories in this snapshot: ${check.observed.memories.toLocaleString()}.`
          : taskOutcomes[check.observed.outcome]}
      </p>
      {check.expected !== check.actual && (
        <p>
          {check.expected === "violated"
            ? "The comparison required the original problem to reproduce."
            : "The comparison required this copy to meet the rule."}
        </p>
      )}
      {check.gaps.length > 0 && (
        <ul className="list-disc space-y-1 pl-4 text-warn">
          {check.gaps.map((gap, index) => (
            <li key={index}>{gap}</li>
          ))}
        </ul>
      )}
    </>
  );
}

function MatchedCheck({
  label,
  original,
  changed,
}: {
  label: string;
  original?: ExperimentCheck | undefined;
  changed?: ExperimentCheck | undefined;
}) {
  const rule = original ?? changed;
  return (
    <section className="comparison-check" aria-label={label}>
      <h4>{label}</h4>
      {rule && (
        <div className="comparison-rule">
          <p className="font-medium">{ruleLabel(rule.rule_name)}</p>
          <RuleConditions explanation={rule.explanation} />
        </div>
      )}
      <dl className="comparison-arms">
        <div>
          <dt>Original copy</dt>
          <dd>
            <ArmDecision check={original} />
          </dd>
        </div>
        <div>
          <dt>Copy with proposed change</dt>
          <dd>
            <ArmDecision check={changed} />
          </dd>
        </div>
      </dl>
    </section>
  );
}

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
              <details className="mt-2">
                <summary className="cursor-pointer text-accent">
                  See other evidence gaps
                </summary>
                <ul className="list-disc pl-5">
                  {gaps.slice(1).map((gap, index) => (
                    <li key={index}>{gap}</li>
                  ))}
                </ul>
              </details>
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
  const recovered = writeRecovery && report.outcome === "passed";
  return (
    <article className="comparison">
      <h3>
        {recovered
          ? "Changing one memory corrected the answer"
          : outcomes[report.outcome]}
      </h3>
      {recovered && (
        <p className="text-muted">The normal task passed in both copies.</p>
      )}
      <CaptureLimits control={control} treatment={treatment} />
      <MatchedCheck
        label="Stored memory"
        original={control?.state}
        changed={treatment?.state}
      />
      <MatchedCheck
        label="Original task"
        original={control?.behavior}
        changed={treatment?.behavior}
      />
      {report.goal === "recovery" && (
        <MatchedCheck
          label="Normal task after the original task"
          original={control?.regression ?? undefined}
          changed={treatment?.regression ?? undefined}
        />
      )}
    </article>
  );
}
