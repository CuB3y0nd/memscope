import * as Tabs from "@radix-ui/react-tabs";
import type {
  ComparedAnswers,
  ExperimentReport,
  ExperimentCheck,
} from "../../journal/evidence/experiment";
import { RepairDecision } from "./decision";
import { RepairApplication } from "./application";
import { CheckOutcome, ComparisonChecks } from "./checks";
import { RecordedMarkdown } from "../../evidence/markdown";
import { MemoryChange } from "../../evidence/memory-change";

type VerifiedRecovery = NonNullable<ExperimentReport["recovery"]>;

function Answers({
  evidence,
  before,
  after,
}: {
  evidence: ComparedAnswers;
  before: ExperimentCheck | null | undefined;
  after: ExperimentCheck | null | undefined;
}) {
  const sameAnswer = evidence.original === evidence.corrected;
  return (
    <dl className="comparison-answers" data-paired={!sameAnswer}>
      {sameAnswer ? (
        <div>
          <dt>
            Answer in Both Copies
            {before?.actual === after?.actual && <CheckOutcome check={after} />}
          </dt>
          <dd>
            <RecordedMarkdown text={evidence.original} />
          </dd>
        </div>
      ) : (
        <>
          <div>
            <dt>
              Original Copy <CheckOutcome check={before} original />
            </dt>
            <dd>
              <RecordedMarkdown text={evidence.original} />
            </dd>
          </div>
          <div>
            <dt>
              With the Edit <CheckOutcome check={after} />
            </dt>
            <dd>
              <RecordedMarkdown text={evidence.corrected} />
            </dd>
          </div>
        </>
      )}
    </dl>
  );
}

/** Keep the native diff, paired observations and repair authorization on one exact result. */
export function Recovery({
  report,
  evidence,
}: {
  report: ExperimentReport;
  evidence: VerifiedRecovery;
}) {
  const { original_memory, replacement_memory, affected, normal } = evidence;
  const verification = `comparison-${report.reference.id}-${report.reference.revision}`;
  const decision = `decision-${verification}`;
  const offer =
    !report.repair_approval && report.outcome === "passed"
      ? report.repair_offer
      : null;
  return (
    <article
      className="comparison"
      aria-label="Verified memory replacement"
      id={verification}
    >
      <section className="min-w-0 space-y-3" aria-label="Memory change">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3>Tested Memory Change</h3>
          {offer?.declined ? (
            <span className="text-muted">Change declined</span>
          ) : offer ? (
            <button
              type="button"
              className="evidence-link"
              aria-controls={decision}
              onClick={() => document.getElementById(decision)?.focus()}
            >
              Review decision ↓
            </button>
          ) : null}
        </div>
        <MemoryChange before={original_memory} after={replacement_memory} />
        <p className="text-muted">
          Only this memory changed between the two isolated copies.
        </p>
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
            <h3 className="mb-2">Answers to the Same Question</h3>
            <section className="comparison-task" aria-label="Affected task">
              <h4>{affected.task}</h4>
              <Answers
                evidence={affected}
                before={report.control?.behavior}
                after={report.treatment?.behavior}
              />
            </section>
          </Tabs.Content>
          <Tabs.Content value="normal">
            <section className="comparison-task" aria-label="Normal task">
              <h4>{normal.task}</h4>
              <Answers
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
        <RepairApplication approval={report.repair_approval} />
      )}
      {offer && !offer.declined && (
        <RepairDecision
          id={decision}
          offer={offer}
          reference={report.reference}
        />
      )}
    </article>
  );
}
