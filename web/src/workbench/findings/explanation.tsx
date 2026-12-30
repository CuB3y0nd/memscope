import type { ReactNode } from "react";
import { EvidenceQuote } from "../../evidence/highlighted-text";
import { EvidenceLink } from "../../evidence/links";
import { reviewText } from "../../evidence/finding-title";
import { useObservation } from "../../evidence/observation";
import { EvidenceComparison, EvidenceSource } from "./evidence-comparison";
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
  const sourceLabel =
    evidence?.conversation?.field === "extraction_recent_messages"
      ? "Earlier User Message"
      : "Source Message";
  const sourceTime = evidence?.source_time;
  const sourceDate = sourceTime && (
    <EvidenceLink
      reference={{
        kind: "event",
        source: sourceTime.basis.source_id,
        id: sourceTime.basis.event_id,
        through: finding.through,
      }}
    >
      {sourceTime.date ?? sourceTime.instant}
    </EvidenceLink>
  );
  const concerns = explanation?.concerns ?? [];
  if (explanation && concerns.length > 0) {
    const review = reviewText(explanation.reason);
    return (
      <section className="finding-source" aria-labelledby="finding-rationale">
        <h2 id="finding-rationale">Why This Was Flagged</h2>
        {comparison.isError && <ReadError error={comparison.error} />}
        <div className="divide-y divide-rule">
          <Concern
            headline={review.headline}
            reason={review.explanation}
            source={
              source && (
                <EvidenceSource label={sourceLabel} metadata={sourceDate}>
                  <EvidenceQuote excerpt={source} />
                </EvidenceSource>
              )
            }
            memory={write ? <EvidenceQuote excerpt={write} /> : null}
            missing={null}
          />
          {concerns.map((concern) => (
            <Concern
              key={concern.write_excerpt}
              headline={concern.headline}
              reason={concern.reason}
              source={
                <EvidenceSource label="Source Message">
                  <ConcernQuote text={concern.source_excerpt.text} />
                </EvidenceSource>
              }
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
          <h2 id="finding-source">Evidence</h2>
          {explanation && comparison.isError && (
            <ReadError error={comparison.error} />
          )}
          <EvidenceComparison
            memory={
              write ? (
                <EvidenceQuote excerpt={write} />
              ) : explanation && comparison.isPending ? (
                <Loading>Reading the excerpt…</Loading>
              ) : (
                <ObservedMemory detail={detail} />
              )
            }
          >
            <EvidenceSource label={sourceLabel} metadata={sourceDate}>
              {source ? (
                <EvidenceQuote excerpt={source} />
              ) : explanation && comparison.isPending ? (
                <Loading>Reading the excerpt…</Loading>
              ) : (
                <p className="text-muted">
                  No verified source excerpt is available.
                </p>
              )}
            </EvidenceSource>
          </EvidenceComparison>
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
  headline: string;
  reason: string;
  source: ReactNode;
  memory: ReactNode;
  missing: string | null;
}) {
  return (
    <section className="grid gap-2 py-4 first:pt-2 last:pb-0">
      <header className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h3 className="text-ink">{headline}</h3>
        {missing && (
          <span className="finding-stage text-xs" data-stage="attention">
            Needs Evidence
          </span>
        )}
      </header>
      {reason && reason !== headline && (
        <p className="max-w-[72ch] text-sm">{reason}</p>
      )}
      {(source || memory) && (
        <EvidenceComparison memory={memory}>
          {source ?? (
            <Unknown>No verified source excerpt is available.</Unknown>
          )}
        </EvidenceComparison>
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
