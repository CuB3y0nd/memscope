import type {
  ComparedAnswers,
  DemoApproval,
  ExperimentReport,
} from "../../journal/evidence/experiment";
import { ComparisonChecks } from "./checks";
import { MemoryChange } from "./memory-change";

type VerifiedRecovery = NonNullable<ExperimentReport["recovery"]>;
type RecoveryReport = ExperimentReport & { recovery: VerifiedRecovery };

function Answers({ evidence }: { evidence: ComparedAnswers }) {
  const sameAnswer = evidence.original === evidence.corrected;
  return (
    <dl className="comparison-answers">
      {sameAnswer ? (
        <div>
          <dt>Answer in both copies</dt>
          <dd>{evidence.original}</dd>
        </div>
      ) : (
        <>
          <div>
            <dt>With the original memory</dt>
            <dd>{evidence.original}</dd>
          </div>
          <div>
            <dt>With the replacement</dt>
            <dd>{evidence.corrected}</dd>
          </div>
        </>
      )}
    </dl>
  );
}

const approvalState = {
  approved: "Approved for the demo, awaiting application",
  expired: "Demo approval expired",
  stale: "Demo approval is out of date",
} as const;

function DemoPermission({
  approval,
  verification,
}: {
  approval: DemoApproval;
  verification: string;
}) {
  const expiry = new Date(Number(approval.expires_at) * 1000);
  return (
    <div className="space-y-1">
      <p className="font-semibold">{approvalState[approval.state]}</p>
      <p className="text-muted">
        {approval.demo} · {approval.state === "expired" ? "Expired" : "Expires"}{" "}
        <time dateTime={expiry.toISOString()}>{expiry.toLocaleString()}</time>
      </p>
      <a className="evidence-link" href={`#${verification}`}>
        See the comparison used for approval
      </a>
    </div>
  );
}

/** Group replays that used exactly the same verified replacement. */
export function groupRecoveries(reports: readonly ExperimentReport[]) {
  const groups = new Map<string, [RecoveryReport, ...RecoveryReport[]]>();
  const summaries: ExperimentReport[] = [];
  for (const report of reports) {
    const { recovery } = report;
    if (!recovery) {
      summaries.push(report);
      continue;
    }
    const key = JSON.stringify([
      recovery.original_memory,
      recovery.replacement_memory,
    ]);
    const current = groups.get(key);
    if (current) current.push({ ...report, recovery });
    else groups.set(key, [{ ...report, recovery }]);
  }
  return { recoveries: Array.from(groups.values()), summaries };
}

/** Present one native change with its actual affected and normal task replays. */
export function Recovery({
  reports,
}: {
  reports: [RecoveryReport, ...RecoveryReport[]];
}) {
  const { original_memory, replacement_memory } = reports[0].recovery;
  const approvals = reports.flatMap(({ demo_approval, reference }) =>
    demo_approval
      ? [
          {
            approval: demo_approval,
            verification: `comparison-${reference.id}`,
          },
        ]
      : [],
  );
  return (
    <article className="comparison" aria-label="Verified memory replacement">
      <section className="min-w-0 space-y-3" aria-label="Memory change">
        <h3>What changed</h3>
        <MemoryChange before={original_memory} after={replacement_memory} />
        <p className="text-muted">
          Verified on isolated copies from the same starting state.
        </p>
      </section>
      <section className="comparison-tasks" aria-label="Affected tasks">
        <h3>How the answers changed</h3>
        {reports.map((report) => {
          const { affected, normal } = report.recovery;
          return (
            <section
              className="comparison-task"
              key={report.reference.id}
              id={`comparison-${report.reference.id}`}
            >
              <h4>{affected.task}</h4>
              <Answers evidence={affected} />
              <details className="comparison-details">
                <summary>Normal task passed in both copies</summary>
                <p className="mt-3 font-medium">{normal.task}</p>
                <Answers evidence={normal} />
              </details>
              <details className="comparison-details">
                <summary>Independent checks</summary>
                <ComparisonChecks report={report} />
              </details>
            </section>
          );
        })}
      </section>
      <section className="comparison-tasks" aria-label="Demo application">
        <h3>Demo application</h3>
        {approvals.length ? (
          approvals.map(({ approval, verification }) => (
            <DemoPermission
              key={verification}
              approval={approval}
              verification={verification}
            />
          ))
        ) : (
          <p className="text-muted">Waiting for separate demo approval.</p>
        )}
      </section>
    </article>
  );
}
