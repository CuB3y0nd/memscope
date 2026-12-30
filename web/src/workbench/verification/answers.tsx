import { RecordedMarkdown } from "../../evidence/markdown";
import type {
  ComparedAnswers,
  ExperimentCheck,
} from "../../journal/evidence/experiment";
import { CheckOutcome } from "./checks";

/** Show the recorded answers together and add outcomes where available. */
export function PairedAnswers({
  evidence,
  before,
  after,
  beforeLabel,
}: {
  evidence: ComparedAnswers;
  before?: ExperimentCheck | null | undefined;
  after?: ExperimentCheck | null | undefined;
  beforeLabel?: string | undefined;
}) {
  const sameAnswer = evidence.original === evidence.corrected;
  return (
    <dl className="comparison-answers" data-paired={!sameAnswer}>
      {sameAnswer ? (
        <div>
          <dt>
            Answer in Both Copies
            {after && before?.actual === after.actual && (
              <CheckOutcome check={after} label={beforeLabel} />
            )}
          </dt>
          <dd>
            <RecordedMarkdown text={evidence.original} />
          </dd>
        </div>
      ) : (
        <>
          <div>
            <dt>
              Original Copy{" "}
              {before && (
                <CheckOutcome check={before} original label={beforeLabel} />
              )}
            </dt>
            <dd>
              <RecordedMarkdown text={evidence.original} />
            </dd>
          </div>
          <div>
            <dt>With the Edit {after && <CheckOutcome check={after} />}</dt>
            <dd>
              <RecordedMarkdown text={evidence.corrected} />
            </dd>
          </div>
        </>
      )}
    </dl>
  );
}
