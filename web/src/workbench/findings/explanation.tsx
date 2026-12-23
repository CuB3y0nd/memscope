import { EvidenceQuote } from "../../evidence/highlighted-text";
import { reviewText } from "../../evidence/finding-title";
import { EvidenceLink } from "../../evidence/links";
import { useFindingEvidence } from "./use-evidence";
import {
  findingPath,
  type FindingDetail,
} from "../../journal/evidence/finding";
import { capturedEvent } from "../../journal/evidence/references";
import { Loading, ReadError, Unknown } from "../../ui/status";
import { useFindingObservation } from "./observation";

/** Put the published source and flagged memory next to the reviewer's reasoning. */
export function FindingExplanation({ detail }: { detail: FindingDetail }) {
  const { explanation, finding } = detail;
  const isMutation = finding.subject_kind === "mutation";
  const comparison = useFindingEvidence(
    explanation ? findingPath(finding) : undefined,
  );
  const evidence = comparison.isSuccess ? comparison.data : null;
  const source = evidence?.source;
  const write = evidence?.memory;
  const extraction = evidence?.extraction;
  const review = explanation && reviewText(explanation.reason);
  const rationale =
    review && review.explanation !== review.headline
      ? review.explanation
      : null;

  return (
    <>
      {isMutation && (
        <section className="detail-stack" aria-label="Source and memory">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3>Source and memory</h3>
            {extraction && (
              <EvidenceLink
                reference={capturedEvent(
                  extraction.source_id,
                  extraction.event_id,
                  finding.through,
                )}
              >
                View conversation
              </EvidenceLink>
            )}
          </div>
          {explanation && comparison.isError && (
            <ReadError error={comparison.error} />
          )}
          <div className="evidence-quotes" data-layout="columns">
            <figure>
              <figcaption>Original input excerpt</figcaption>
              {source ? (
                <EvidenceQuote excerpt={source} />
              ) : explanation && comparison.isPending ? (
                <Loading>Reading the excerpt…</Loading>
              ) : (
                <p className="text-muted">
                  No verified excerpt from a user message is available.
                </p>
              )}
            </figure>
            <figure>
              <figcaption>
                {write ? "Stored memory excerpt" : "Stored memory"}
              </figcaption>
              {write ? (
                <EvidenceQuote excerpt={write} />
              ) : explanation && comparison.isPending ? (
                <Loading>Reading the excerpt…</Loading>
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
          <p className="max-w-[72ch] text-base leading-relaxed wrap-anywhere whitespace-pre-line">
            {rationale}
          </p>
        </section>
      )}
    </>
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
