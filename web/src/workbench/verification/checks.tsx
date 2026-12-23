import { Disclosure } from "../../ui/disclosure";
import type {
  ExperimentCheck,
  ExperimentReport,
} from "../../journal/evidence/experiment";
import { checkLabel } from "../../checks/approval";
import { CheckQuestion } from "../../checks/explanation";

type CheckRow = {
  label: string;
  before: ExperimentCheck | undefined;
  after: ExperimentCheck | undefined;
};

/** Human-readable independent outcomes in a comparison or a fresh recheck. */
export const results = {
  satisfied: "Passed",
  violated: "Failed",
  inconclusive: "Could not verify",
  not_applicable: "Check did not apply",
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

function CheckDetails({ row }: { row: CheckRow }) {
  const check = row.before ?? row.after;
  if (!check) return row.label;
  const gaps = [row.before, row.after].flatMap((check) => check?.gaps ?? []);
  return (
    <Disclosure label={row.label}>
      <div className="space-y-2 pt-2 text-muted">
        <p className="font-medium">{checkLabel(check.check_name)}</p>
        <CheckQuestion explanation={check.explanation} />
        {gaps.length > 0 && (
          <ul className="list-disc space-y-1 ps-4 text-warn">
            {Array.from(new Set(gaps), (gap) => (
              <li key={gap}>{gap}</li>
            ))}
          </ul>
        )}
      </div>
    </Disclosure>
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
              <CheckDetails row={row} />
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
