import { RecordedMarkdown } from "../../evidence/markdown";
import type { FindingDetail } from "../../journal/evidence/finding";
import { reasonText } from "./status";

type Attempt = FindingDetail["repair_attempts"][number];

/** Show the failed edit and observations that prompted a revision. */
export function RepairAttempts({ attempts }: { attempts: Attempt[] }) {
  if (!attempts.some((attempt) => attempt.stops.length)) return null;
  return (
    <section className="finding-section" aria-labelledby="repair-attempts">
      <h2 id="repair-attempts">Repair Attempts</h2>
      <ol className="grid gap-4">
        {attempts.map(
          ({ experiment, candidate, execution, stops, evidence, verified }) => (
            <li
              className="grid gap-2 rounded-lg border border-[var(--gray-6)] p-4"
              key={experiment}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3>
                  Run {execution} ·{" "}
                  {candidate === 1 ? "Original Edit" : "Revised Edit"}
                </h3>
                <span
                  className="finding-stage"
                  data-stage={
                    verified ? "verified" : stops.length ? "attention" : "open"
                  }
                >
                  {verified
                    ? "Passed"
                    : stops.length
                      ? "Did Not Qualify"
                      : "No Verdict Yet"}
                </span>
              </div>
              {stops.length > 0 && (
                <ul className="grid gap-1 text-sm">
                  {stops.map((reason) => (
                    <li key={reason}>{reasonText(reason)}</li>
                  ))}
                </ul>
              )}
              {evidence && (
                <div className="grid gap-3 text-sm">
                  <div>
                    <h4>Proposed Memory</h4>
                    <p className="whitespace-pre-wrap">
                      {evidence.replacement_memory}
                    </p>
                  </div>
                  {stops.includes("answer_not_fixed") && (
                    <div>
                      <h4>{evidence.affected.task}</h4>
                      <RecordedMarkdown text={evidence.affected.corrected} />
                    </div>
                  )}
                  {stops.includes("baseline_failed") && (
                    <div>
                      <h4>Original Answer · {evidence.normal.task}</h4>
                      <RecordedMarkdown text={evidence.normal.original} />
                    </div>
                  )}
                  {stops.includes("regression") && (
                    <div>
                      <h4>{evidence.normal.task}</h4>
                      <RecordedMarkdown text={evidence.normal.corrected} />
                    </div>
                  )}
                </div>
              )}
            </li>
          ),
        )}
      </ol>
    </section>
  );
}
