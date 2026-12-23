import { Disclosure } from "../../ui/disclosure";
import type {
  ComparedAnswers,
  ExperimentReport,
} from "../../journal/evidence/experiment";
import { RepairDecision } from "./decision";
import { RepairApplication } from "./application";
import { ComparisonChecks } from "./checks";
import { MemoryChange } from "./memory-change";

type VerifiedRecovery = NonNullable<ExperimentReport["recovery"]>;

/** Render a model's paired emphasis as text. Keep the exact original
 * punctuation in the DOM for evidence checks. Never interpret links or HTML.
 */
function Answer({ text }: { text: string }) {
  return (
    <dd>
      {text.split(/(\*\*[^*\r\n]+\*\*)/u).map((part, index) =>
        index % 2 === 0 ? (
          part
        ) : (
          <strong key={index}>
            <span hidden>**</span>
            {part.slice(2, -2)}
            <span hidden>**</span>
          </strong>
        ),
      )}
    </dd>
  );
}

function Answers({ evidence }: { evidence: ComparedAnswers }) {
  const sameAnswer = evidence.original === evidence.corrected;
  return (
    <dl className="comparison-answers">
      {sameAnswer ? (
        <div>
          <dt>Answer in both copies</dt>
          <Answer text={evidence.original} />
        </div>
      ) : (
        <>
          <div>
            <dt>With the original memory</dt>
            <Answer text={evidence.original} />
          </div>
          <div>
            <dt>With the replacement</dt>
            <Answer text={evidence.corrected} />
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
      {report.repair_approval && (
        <RepairApplication approval={report.repair_approval} />
      )}
      <section className="min-w-0 space-y-3" aria-label="Memory change">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3>What changed</h3>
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
      <section className="comparison-tasks" aria-label="Affected tasks">
        <h3>How the answers changed</h3>
        <section className="comparison-task">
          <h4>{affected.task}</h4>
          <Answers evidence={affected} />
          <Disclosure
            className="comparison-details"
            label="Normal task passed in both copies"
          >
            <p className="mt-3 font-medium wrap-anywhere">{normal.task}</p>
            <Answers evidence={normal} />
          </Disclosure>
          <Disclosure className="comparison-details" label="Independent checks">
            <ComparisonChecks report={report} />
          </Disclosure>
        </section>
      </section>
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
