import { skipToken, useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { readJournal } from "../../journal/client";
import { findingExperiments } from "../../journal/evidence/experiment";
import { Loading, ReadError, Unknown } from "../../ui/status";
import { Comparison } from "./comparison";

/** Open authorized sealed comparisons for the currently selected Finding. */
export function Verification({ finding }: { finding: string | undefined }) {
  const result = useQuery({
    queryKey: ["findings", finding, "experiments"],
    queryFn:
      finding === undefined
        ? skipToken
        : ({ signal }) =>
            readJournal(
              `findings/${finding}/experiments`,
              findingExperiments,
              signal,
            ),
  });

  return (
    <section
      className="surface investigation-panel"
      aria-label="Experiment verification"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-xl font-semibold">Repair verification</h2>
        {finding !== undefined && (
          <Link
            className="evidence-link"
            to="/workspace"
            search={{ view: "evidence", finding }}
          >
            See the finding evidence
          </Link>
        )}
      </div>
      {finding === undefined && (
        <Unknown>
          Choose a Finding to see its approved repair comparisons.
        </Unknown>
      )}
      {finding !== undefined && result.isPending && (
        <Loading>Reading comparisons…</Loading>
      )}
      {result.isError && <ReadError error={result.error} />}
      {result.isSuccess && result.data.experiments.length === 0 && (
        <Unknown>No comparison has been published for this finding.</Unknown>
      )}
      {result.isSuccess &&
        result.data.experiments.map((report) => (
          <Comparison key={report.reference.revision} report={report} />
        ))}
      {result.isSuccess && result.data.truncated && (
        <p className="text-muted">
          Showing the eight most recent approved comparisons.
        </p>
      )}
    </section>
  );
}
