import { Disclosure } from "../../ui/disclosure";
import { useLocation } from "@tanstack/react-router";
import type { z } from "zod";
import type { findingExperiments } from "../../journal/evidence/experiment";
import { Loading, ReadError, Unknown } from "../../ui/status";
import { Comparison, outcomes } from "./comparison";
import { Recovery } from "./recovery";
import { repairStages } from "./repair-state";

/** Open authorized sealed comparisons for the currently selected Finding. */
export function Verification({
  result,
  error,
}: {
  result: z.infer<typeof findingExperiments> | undefined;
  error: Error | null;
}) {
  const selected = useLocation({ select: (location) => location.hash });
  return (
    <section
      className="finding-section"
      id="repair-tests"
      aria-label="Experiment verification"
    >
      <h2>Repair Experiment</h2>
      {!result && !error && <Loading>Reading comparisons…</Loading>}
      {error && <ReadError error={error} />}
      {!error && result?.experiments.length === 0 && (
        <Unknown>No comparison has been published for this finding.</Unknown>
      )}
      {!error &&
        result?.experiments.map((report, index) => {
          const { reference, repair_approval, recovery } = report;
          const key = reference.id + "/" + reference.revision;
          const comparison = recovery ? (
            <Recovery key={key} report={report} evidence={recovery} />
          ) : (
            <Comparison key={key} report={report} />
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
                    ? repairStages[repair_approval.state].label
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
      {!error && result?.truncated && (
        <p className="text-muted">
          Showing the eight most recent approved comparisons.
        </p>
      )}
    </section>
  );
}
