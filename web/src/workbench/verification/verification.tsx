import { Disclosure } from "../../ui/disclosure";
import { useQuery } from "@tanstack/react-query";
import { Link, useLocation } from "@tanstack/react-router";
import type { FindingDetail } from "../../journal/evidence/finding";
import { Loading, ReadError, Unknown } from "../../ui/status";
import { approvalState } from "./application";
import { Comparison, outcomes } from "./comparison";
import { comparisonQuery } from "./query";
import { Recovery } from "./recovery";

/** Open authorized sealed comparisons for the currently selected Finding. */
export function Verification({
  finding,
  subject,
}: {
  finding: string;
  subject: FindingDetail["finding"]["subject_kind"];
}) {
  const selected = useLocation({ select: (location) => location.hash });
  const result = useQuery(comparisonQuery(finding));
  return (
    <section
      className="surface investigation-panel"
      aria-label="Experiment verification"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-xl font-semibold">Repair verification</h2>
        <Link
          className="evidence-link"
          to="/findings"
          search={{ view: "evidence", finding }}
        >
          See the finding evidence
        </Link>
      </div>
      {result.isPending && <Loading>Reading comparisons…</Loading>}
      {result.isError && <ReadError error={result.error} />}
      {result.isSuccess && result.data.experiments.length === 0 && (
        <Unknown>No comparison has been published for this finding.</Unknown>
      )}
      {result.isSuccess &&
        result.data.experiments.map((report, index) => {
          const { reference, repair_approval, recovery } = report;
          const key = reference.id + "/" + reference.revision;
          const comparison = recovery ? (
            <Recovery key={key} report={report} evidence={recovery} />
          ) : (
            <Comparison
              key={key}
              report={report}
              writeRecovery={subject === "mutation"}
            />
          );
          const anchor = "comparison-" + reference.id;
          if (index === 0)
            return (
              <div key={key} id={anchor} className="w-full min-w-0">
                {comparison}
              </div>
            );
          return (
            <Disclosure
              id={anchor}
              defaultOpen={selected === anchor}
              className="comparison-details w-full"
              key={key + String(selected === anchor)}
              label={
                <>
                  Earlier comparison ·{" "}
                  {repair_approval
                    ? approvalState[repair_approval.state]
                    : outcomes[report.outcome]}
                  {recovery && (
                    <span className="mt-1 block text-ink wrap-anywhere">
                      {recovery.affected.task}
                    </span>
                  )}
                </>
              }
            >
              <div className="mt-4">{comparison}</div>
            </Disclosure>
          );
        })}
      {result.isSuccess && result.data.truncated && (
        <p className="text-muted">
          Showing the eight most recent approved comparisons.
        </p>
      )}
    </section>
  );
}
