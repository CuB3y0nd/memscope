import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { readJournal } from "../../journal/client";
import { findingExperiments } from "../../journal/evidence/experiment";
import type { FindingDetail } from "../../journal/evidence/finding";
import { Loading, ReadError, Unknown } from "../../ui/status";
import { Comparison } from "./comparison";

/** Open authorized sealed comparisons for the currently selected Finding. */
export function Verification({
  finding,
  subject,
}: {
  finding: string;
  subject: FindingDetail["finding"]["subject_kind"];
}) {
  const result = useQuery({
    queryKey: ["findings", finding, "experiments"],
    queryFn: ({ signal }) =>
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
        result.data.experiments.map((report) => (
          <Comparison
            key={report.reference.revision}
            report={report}
            writeRecovery={subject === "mutation"}
          />
        ))}
      {result.isSuccess && result.data.truncated && (
        <p className="text-muted">
          Showing the eight most recent approved comparisons.
        </p>
      )}
    </section>
  );
}
