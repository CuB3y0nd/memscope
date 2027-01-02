import * as Tabs from "@radix-ui/react-tabs";
import { RecordedMarkdown } from "../../evidence/markdown";
import type { ExperimentReport } from "../../journal/evidence/experiment";
import type { UsageRepair } from "../../journal/evidence/usage-repair";
import { RepairApplication } from "./application";
import { PairedAnswers } from "./answers";
import { ComparisonChecks } from "./checks";
import { RepairDecision, type RepairScope } from "./decision";

/** Present a recall patch with the same evidence and decision layout as a memory edit. */
export function UsageRecovery({
  report,
  repair,
  scope,
}: {
  report: ExperimentReport;
  repair: UsageRepair;
  scope: RepairScope;
}) {
  const verification = `comparison-${report.reference.id}-${report.reference.revision}`;
  const offer = report.repair_approval ? null : report.repair_offer;
  const before = repair.original_recall;
  const after = repair.repair_recall;
  return (
    <article
      className="comparison"
      aria-label="Verified context repair"
      id={verification}
    >
      <section className="min-w-0 space-y-3" aria-label="Recall change">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3>Tested Recall Change</h3>
          {offer?.declined ? (
            <span className="text-muted">Change declined</span>
          ) : null}
        </div>
        <dl className="comparison-answers" data-paired>
          <div>
            <dt>Original Context</dt>
            <dd>
              <code>
                top_k = {before.top_k}, limit = {before.limit}
              </code>
            </dd>
          </div>
          <div>
            <dt>With the Edit</dt>
            <dd>
              <code>
                top_k = {after.top_k}, limit = {after.limit}
              </code>
            </dd>
          </div>
        </dl>
        <p className="text-sm text-muted">
          Tested once on an isolated copy of the original checkpoint. Stored
          memories stay unchanged.
        </p>
      </section>
      <section
        className="comparison-tasks"
        aria-label="Task answers and checks"
      >
        <Tabs.Root defaultValue="affected" className="detail-tabs">
          <Tabs.List aria-label="Experiment Results">
            <Tabs.Trigger value="affected">Affected Task</Tabs.Trigger>
            <Tabs.Trigger value="confirmation">
              Repair Confirmation
            </Tabs.Trigger>
            <Tabs.Trigger value="checks">Independent Checks</Tabs.Trigger>
          </Tabs.List>
          <Tabs.Content value="affected">
            <section className="comparison-task" aria-label="Affected task">
              <h4>{repair.question}</h4>
              <section
                aria-label="Expected answer"
                className="comparison-limit"
              >
                <h4>Expected answer after repair</h4>
                <RecordedMarkdown text={repair.expected_answer} />
                <p className="text-sm text-muted">
                  The independent repair prediction. The actual original and
                  repaired answers appear below.
                </p>
              </section>
              <PairedAnswers
                evidence={{
                  task: repair.question,
                  original: repair.original_answer,
                  corrected: repair.repaired_answer,
                }}
                before={report.control?.behavior}
                after={report.treatment?.behavior}
              />
            </section>
          </Tabs.Content>
          <Tabs.Content value="confirmation">
            <section
              className="comparison-task"
              aria-label="Repair confirmation"
            >
              <h4>{repair.confirmation_question}</h4>
              <RecordedMarkdown text={repair.confirmation_answer} />
            </section>
          </Tabs.Content>
          <Tabs.Content value="checks">
            <ComparisonChecks report={report} context />
          </Tabs.Content>
        </Tabs.Root>
      </section>
      {report.repair_approval && (
        <RepairApplication approval={report.repair_approval} context />
      )}
      {offer && !offer.declined && (
        <RepairDecision
          offer={offer}
          reference={report.reference}
          scope={scope}
          stateCorrection={false}
          changeCount={1}
          recall
        />
      )}
    </article>
  );
}
