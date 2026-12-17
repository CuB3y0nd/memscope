import type { FindingDetail } from "../../journal/evidence/finding";
import { Loading, ReadError, Unknown } from "../../ui/status";
import { useFindingObservation } from "./observation";
import { reviewText } from "./subject";

const highlight = "rounded-sm px-0.5";

/** Put the published source and flagged memory next to the reviewer's reasoning. */
export function FindingExplanation({ detail }: { detail: FindingDetail }) {
  const { explanation, finding } = detail;
  const isMutation = finding.subject_kind === "mutation";
  const source = explanation?.source_excerpt?.text;
  const write = explanation?.write_excerpt;
  const review = explanation && reviewText(explanation.reason);
  const rationale =
    review && review.explanation !== review.headline
      ? review.explanation
      : null;

  return (
    <>
      {(source || write || isMutation) && (
        <section className="detail-stack" aria-label="Source and memory">
          <h3>Source and memory</h3>
          <div className="finding-quotes">
            <figure>
              <figcaption>Original input excerpt</figcaption>
              {source ? (
                <Quote text={source} />
              ) : (
                <p className="text-muted">
                  No source excerpt was published for this finding.
                </p>
              )}
            </figure>
            <figure>
              <figcaption>
                {write ? "Stored memory excerpt" : "Stored memory"}
              </figcaption>
              {write ? (
                <Quote text={write} />
              ) : (
                <ObservedMemory detail={detail} />
              )}
            </figure>
          </div>
        </section>
      )}
      {rationale && (
        <section className="detail-stack" aria-label="Why this was flagged">
          <h3>Why this was flagged</h3>
          <p className="max-w-[75ch] wrap-anywhere whitespace-pre-line">
            {rationale}
          </p>
        </section>
      )}
    </>
  );
}

function Quote({ text }: { text: string }) {
  return (
    <blockquote className="wrap-anywhere whitespace-pre-wrap">
      <p>
        <mark className={highlight}>{text}</mark>
      </p>
    </blockquote>
  );
}

function ObservedMemory({ detail }: { detail: FindingDetail }) {
  const { subject, through } = detail.finding;
  const observation = useFindingObservation(
    subject.source_id,
    subject.event_id,
  );
  if (observation.isPending)
    return <Loading>Reading the checked write…</Loading>;
  if (observation.isError) return <ReadError error={observation.error} />;
  const { payload } = observation.data.observation;
  if (
    payload.kind !== "mutation" ||
    payload.change !== "write" ||
    payload.text === null ||
    BigInt(observation.data.position) > BigInt(through)
  ) {
    return <Unknown>The checked memory text is unavailable.</Unknown>;
  }
  return (
    <blockquote className="wrap-anywhere whitespace-pre-wrap">
      <p>{payload.text}</p>
    </blockquote>
  );
}
