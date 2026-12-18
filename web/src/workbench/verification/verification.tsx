import { useQuery } from "@tanstack/react-query";
import { Link, useLocation } from "@tanstack/react-router";
import { readJournal } from "../../journal/client";
import { findingExperiments } from "../../journal/evidence/experiment";
import type { FindingDetail } from "../../journal/evidence/finding";
import { Loading, ReadError, Unknown } from "../../ui/status";
import { approvalState } from "./application";
import { Comparison, outcomes } from "./comparison";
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
  const result = useQuery({
    queryKey: ["findings", finding, "experiments"],
    queryFn: ({ signal }) =>
      readJournal(
        `findings/${finding}/experiments`,
        findingExperiments,
        signal,
      ),
    refetchInterval: (query) =>
      query.state.data?.experiments.some(
        ({ repair_approval }) =>
          repair_approval &&
          ["approved", "applying", "committed", "rechecking"].includes(
            repair_approval.state,
          ),
      )
        ? 30_000
        : false,
  });
  return (
    <section
      className="surface investigation-panel"
      aria-label="Experiment verification"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-xl font-semibold">Repair verification</h2>
        <Link
          className="evidence-link"
          to="/workbench"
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
            <details
              id={anchor}
              open={selected === anchor}
              className="comparison-details w-full"
              key={key}
            >
              <summary>
                Earlier comparison ·{" "}
                {repair_approval
                  ? approvalState[repair_approval.state]
                  : outcomes[report.outcome]}
                {recovery && (
                  <span className="mt-1 block text-ink wrap-anywhere">
                    {recovery.affected.task}
                  </span>
                )}
              </summary>
              <div className="mt-4">{comparison}</div>
            </details>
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
