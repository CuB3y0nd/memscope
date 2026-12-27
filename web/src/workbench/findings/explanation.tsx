import type { ReactNode } from "react";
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
  const concerns = explanation?.concerns ?? [];
  if (explanation && concerns.length > 0) {
    const review = reviewText(explanation.reason);
    return (
      <section className="finding-source" aria-labelledby="finding-rationale">
        <h2 id="finding-rationale">Why This Was Flagged</h2>
        {comparison.isError && <ReadError error={comparison.error} />}
        <div className="divide-y divide-rule">
          <Concern
            headline={null}
            reason={
              review.explanation === review.headline ? "" : review.explanation
            }
            source={source ? <EvidenceQuote excerpt={source} /> : null}
            memory={write ? <EvidenceQuote excerpt={write} /> : null}
            missing={null}
          />
          {concerns.map((concern) => (
            <Concern
              key={concern.write_excerpt}
              headline={concern.headline}
              reason={concern.reason}
              source={<ConcernQuote text={concern.source_excerpt.text} />}
              memory={<ConcernQuote text={concern.write_excerpt} />}
              missing={concern.evidence_needed}
            />
          ))}
        </div>
      </section>
    );
  }
  return (
    <>
      <FindingRationale explanation={explanation} />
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

function ConcernQuote({ text }: { text: string }) {
  return (
    <blockquote className="wrap-anywhere whitespace-pre-wrap">
      <mark>{text}</mark>
    </blockquote>
  );
}

function Concern({
  headline,
  reason,
  source,
  memory,
  missing,
}: {
  headline: string | null;
  reason: string;
  source: ReactNode;
  memory: ReactNode;
  missing: string | null;
}) {
  return (
    <section className="grid gap-2 py-4 first:pt-2 last:pb-0">
      <header className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        {headline && <h3 className="text-ink">{headline}</h3>}
        <span
          className="finding-stage text-xs"
          data-stage={missing ? "attention" : "open"}
        >
          {missing ? "Needs Evidence" : "Confirmed"}
        </span>
      </header>
      {reason && reason !== headline && (
        <p className="max-w-[72ch] text-sm">{reason}</p>
      )}
      {(source || memory) && (
        <div className="evidence-quotes" data-layout="columns">
          <figure>
            <figcaption>Original Input</figcaption>
            {source}
          </figure>
          <figure>
            <figcaption>Stored Memory</figcaption>
            {memory}
          </figure>
        </div>
      )}
      {missing && <p className="max-w-[72ch] text-sm text-muted">{missing}</p>}
    </section>
  );
}

/** Show the published reasoning without repeating the Finding's title. */
export function FindingRationale({
  explanation,
}: {
  explanation: FindingDetail["explanation"];
}) {
  const review = explanation && reviewText(explanation.reason);
  return (
    <section className="finding-reason" aria-labelledby="finding-rationale">
      <h2 id="finding-rationale">Why This Was Flagged</h2>
      {review && review.explanation !== review.headline ? (
        <p className="finding-rationale">{review.explanation}</p>
      ) : (
        <p className="text-muted">
          {review
            ? "The approved check recorded a violation."
            : "No review explanation was published."}
        </p>
      )}
    </section>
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
