import type {
  ExperimentCheck,
  ExperimentReport,
} from "../../journal/evidence/experiment";
import { ruleLabel } from "../../rules/approval";
import { RuleConditions } from "../../rules/explanation";

type CheckRow = {
  label: string;
  before: ExperimentCheck | undefined;
  after: ExperimentCheck | undefined;
};

const results = {
  satisfied: "Passed",
  violated: "Violated the rule",
  inconclusive: "Could not verify",
  not_applicable: "Rule did not apply",
} as const;

function Decision({
  check,
  original,
}: {
  check: ExperimentCheck | undefined;
  original: boolean;
}) {
  if (!check) return <span className="text-muted">No result</span>;
  const reproduced =
    original && check.expected === "violated" && check.actual === "violated";
  return (
    <span
      className={
        reproduced || check.actual !== check.expected
          ? "font-medium text-warn"
          : "font-medium"
      }
    >
      {reproduced ? "Problem reproduced" : results[check.actual]}
    </span>
  );
}

function RuleDetails({ row }: { row: CheckRow }) {
  const rule = row.before ?? row.after;
  if (!rule) return row.label;
  const gaps = [row.before, row.after].flatMap((check) => check?.gaps ?? []);
  return (
    <details className="comparison-rule">
      <summary className="cursor-pointer">{row.label}</summary>
      <div className="space-y-2 pt-2 text-muted">
        <p className="font-medium">{ruleLabel(rule.rule_name)}</p>
        <RuleConditions explanation={rule.explanation} />
        {gaps.length > 0 && (
          <ul className="list-disc space-y-1 ps-4 text-warn">
            {Array.from(new Set(gaps), (gap) => (
              <li key={gap}>{gap}</li>
            ))}
          </ul>
        )}
      </div>
    </details>
  );
}

/** Align the independent decisions for each check with both experiment arms. */
export function ComparisonChecks({ report }: { report: ExperimentReport }) {
  const { control, treatment, goal } = report;
  const rows: CheckRow[] = [
    {
      label: "Stored memory",
      before: control?.state,
      after: treatment?.state,
    },
    {
      label: "Original task",
      before: control?.behavior,
      after: treatment?.behavior,
    },
  ];
  if (goal === "recovery") {
    rows.push({
      label: "Normal task",
      before: control?.regression ?? undefined,
      after: treatment?.regression ?? undefined,
    });
  }
  return (
    <table className="comparison-checks" aria-label="Independent checks">
      <thead>
        <tr>
          <th scope="col">Check</th>
          <th scope="col">Original</th>
          <th scope="col">With change</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.label}>
            <th scope="row" aria-label={row.label}>
              <RuleDetails row={row} />
            </th>
            <td>
              <Decision check={row.before} original />
            </td>
            <td>
              <Decision check={row.after} original={false} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
