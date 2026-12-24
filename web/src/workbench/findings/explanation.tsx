import { EvidenceQuote } from "../../evidence/highlighted-text";
import { reviewText } from "../../evidence/finding-title";
import { useObservation } from "../../evidence/observation";
import { useFindingEvidence } from "./use-evidence";
import {
  findingPath,
  type FindingDetail,
} from "../../journal/evidence/finding";
import { Loading, ReadError, Unknown } from "../../ui/status";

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
  const review = explanation && reviewText(explanation.reason);
  const rationale = review?.explanation;

  return (
    <>
      <section className="finding-reason" aria-labelledby="finding-rationale">
        <h2 id="finding-rationale">Why This Was Flagged</h2>
        {rationale && rationale !== review.headline ? (
          <p className="finding-rationale">{rationale}</p>
        ) : (
          <p className="text-muted">
            {rationale
              ? "The approved check recorded a violation."
              : "No review explanation was published."}
          </p>
        )}
      </section>
      {isMutation && (
        <section className="finding-source" aria-labelledby="finding-source">
          <h3 id="finding-source">Source and Memory</h3>
          {explanation && comparison.isError && (
            <ReadError error={comparison.error} />
          )}
          <div className="evidence-quotes" data-layout="columns">
            <figure>
              <figcaption>Original Input</figcaption>
              {source ? (
                <EvidenceQuote excerpt={source} />
              ) : explanation && comparison.isPending ? (
                <Loading>Reading the excerpt…</Loading>
              ) : (
                <p className="text-muted">
                  No verified source excerpt is available.
                </p>
              )}
            </figure>
            <figure>
              <figcaption>Stored Memory</figcaption>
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
    </>
  );
}

function ObservedMemory({ detail }: { detail: FindingDetail }) {
  const { subject, through } = detail.finding;
  const observation = useObservation(subject.source_id, subject.event_id);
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
