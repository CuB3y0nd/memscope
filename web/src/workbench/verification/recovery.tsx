import * as Tabs from "@radix-ui/react-tabs";
import {
  qualifiesRepair,
  type ExperimentReport,
} from "../../journal/evidence/experiment";
import { RepairDecision, type RepairScope } from "./decision";
import { RepairApplication } from "./application";
import { ComparisonChecks } from "./checks";
import { PairedAnswers } from "./answers";
import { TestedMemoryChanges } from "./memory-changes";

type VerifiedRecovery = NonNullable<ExperimentReport["recovery"]>;

/** Keep the native diff, paired observations and repair authorization on one exact result. */
export function Recovery({
  report,
  evidence,
  scope,
}: {
  report: ExperimentReport;
  evidence: VerifiedRecovery;
  scope: RepairScope;
}) {
  const { original_memory, replacement_memory, affected, normal, edits } =
    evidence;
  const changedPrimary = original_memory !== replacement_memory;
  const changedCount =
    Number(changedPrimary) + (evidence.related_changes?.length ?? 0);
  const covered = new Set(edits?.flatMap((edit) => edit.concerns));
  const verification = `comparison-${report.reference.id}-${report.reference.revision}`;
  const qualified = qualifiesRepair(report.outcome);
  const stateCorrection = report.outcome === "state_correction_verified";
  const offer =
    qualified && !report.repair_approval ? report.repair_offer : null;
  const waitingForScope = Boolean(
    offer &&
    changedPrimary &&
    ((scope.concerns && scope.concerns.length > 1 && !covered.size) ||
      (covered.size > 0 &&
        (!scope.concerns ||
          [...covered].some((index) => !scope.concerns?.[index])))),
  );
  return (
    <article
      className="comparison"
      aria-label="Verified memory replacement"
      id={verification}
    >
      <section className="min-w-0 space-y-3" aria-label="Memory change">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3>
            {changedCount > 1
              ? "Tested Memory Changes"
              : "Tested Memory Change"}
          </h3>
          {offer?.declined ? (
            <span className="text-muted">Change declined</span>
          ) : null}
        </div>
        <TestedMemoryChanges evidence={evidence} />
        {!changedPrimary && (
          <p className="text-sm text-muted">
            {scope.current
              ? "The original memory still has an open finding."
              : "This comparison covers the related memory."}
          </p>
        )}
        {covered.size > 0 && scope.concerns && scope.concerns.length > 1 && (
          <ul className="divide-y divide-rule" aria-label="Patch scope">
            {scope.concerns.map(({ headline, evidenceNeeded }, index) => (
              <li
                key={index}
                className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 py-2.5"
              >
                <span>{headline}</span>
                <span
                  className="finding-stage text-xs"
                  data-stage={
                    covered.has(index) && qualified ? "verified" : "attention"
                  }
                >
                  {covered.has(index)
                    ? qualified
                      ? evidenceNeeded
                        ? "Wording Verified"
                        : "Verified In This Patch"
                      : "Included In This Patch"
                    : evidenceNeeded
                      ? "Still Needs Evidence"
                      : "Outside This Patch"}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section
        className="comparison-tasks"
        aria-label="Task answers and checks"
      >
        <Tabs.Root defaultValue="affected" className="detail-tabs">
          <Tabs.List aria-label="Experiment Results">
            <Tabs.Trigger value="affected">Affected Task</Tabs.Trigger>
            <Tabs.Trigger value="normal">Normal Task</Tabs.Trigger>
            <Tabs.Trigger value="checks">Independent Checks</Tabs.Trigger>
          </Tabs.List>
          <Tabs.Content value="affected">
            <section className="comparison-task" aria-label="Affected task">
              <h4>{affected.task}</h4>
              <PairedAnswers
                evidence={affected}
                before={report.control?.behavior}
                after={report.treatment?.behavior}
                beforeLabel={
                  stateCorrection ? "Target Fault Absent" : undefined
                }
              />
            </section>
          </Tabs.Content>
          <Tabs.Content value="normal">
            <section className="comparison-task" aria-label="Normal task">
              <h4>{normal.task}</h4>
              <PairedAnswers
                evidence={normal}
                before={report.control?.regression}
                after={report.treatment?.regression}
              />
            </section>
          </Tabs.Content>
          <Tabs.Content value="checks">
            <ComparisonChecks report={report} />
          </Tabs.Content>
        </Tabs.Root>
      </section>
      {report.repair_approval && (
        <RepairApplication
          approval={report.repair_approval}
          changeCount={changedCount}
        />
      )}
      {waitingForScope && !offer?.declined && (
        <p className="text-sm text-muted" role="status">
          Approval needs the verified list of changes to be available.
        </p>
      )}
      {offer && !offer.declined && !waitingForScope && (
        <RepairDecision
          offer={offer}
          reference={report.reference}
          scope={scope}
          stateCorrection={stateCorrection}
          changeCount={changedCount}
        />
      )}
    </article>
  );
}
