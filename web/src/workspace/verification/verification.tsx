import { skipToken, useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { ClipboardCheck } from "lucide-react";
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
      className="surface min-w-0 space-y-4 p-4 sm:p-6"
      aria-label="Experiment verification"
    >
      <div className="flex items-center gap-3">
        <span className="section-icon size-10">
          <ClipboardCheck aria-hidden="true" size={21} />
        </span>
        <h2 className="text-xl font-semibold">Repair verification</h2>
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
        <Unknown>No approved comparisons for this Finding revision.</Unknown>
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
      <div className="flex flex-wrap gap-2">
        {finding !== undefined && (
          <Link
            className="button"
            to="/workspace"
            search={{ view: "overview", finding }}
          >
            Open Finding evidence
          </Link>
        )}
        <Link className="button" to="/setup">
          View runtime status
        </Link>
      </div>
    </section>
  );
}
