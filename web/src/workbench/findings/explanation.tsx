import type { ReactNode } from "react";
import { z } from "zod";
import {
  EvidenceQuote,
  HighlightedText,
} from "../../evidence/highlighted-text";
import { EvidenceLink } from "../../evidence/links";
import { reviewText } from "../../evidence/finding-title";
import { useObservation } from "../../evidence/observation";
import { CapturedValue } from "../../evidence/inspector/content";
import type { Event } from "../../journal/evidence/event";
import type { UsagePublication } from "../../journal/evidence/usage-repair";
import { EvidenceComparison, EvidenceSource } from "./evidence-comparison";
import { useFindingEvidence } from "./use-evidence";
import {
  findingPath,
  type FindingDetail,
  type FindingExcerpt,
} from "../../journal/evidence/finding";
import { Loading, ReadError, Unknown } from "../../ui/status";

/** Put the published source and flagged memory next to the reviewer's reasoning. */
export function FindingExplanation({ detail }: { detail: FindingDetail }) {
  const { explanation, finding } = detail;
  const isMutation = finding.subject_kind === "mutation";
  const isContext = finding.subject_kind === "context_use";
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
  if (isContext) return <ContextComparison detail={detail} />;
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

const requestMessages = z.object({
  messages: z.array(z.object({ role: z.string(), content: z.string() })),
});

type ContextPayload = Extract<
  Event["observation"]["payload"],
  { kind: "context_use" }
>;

function currentRequest(payload: ContextPayload): string | null {
  if (payload.request.status !== "available") return null;
  const text = payload.request.text;
  try {
    const parsed = requestMessages.safeParse(JSON.parse(text));
    const last = parsed.data?.messages.at(-1);
    if (last?.role === "user") return last.content;
  } catch {}
  return text;
}

function ContextComparison({ detail }: { detail: FindingDetail }) {
  const { subject, through } = detail.finding;
  const observation = useObservation(subject.source_id, subject.event_id);
  const review = detail.explanation && reviewText(detail.explanation.reason);
  return (
    <section className="finding-source" aria-labelledby="finding-rationale">
      <h2 id="finding-rationale">Why This Was Flagged</h2>
      {observation.isPending && (
        <Loading>Reading the checked model request…</Loading>
      )}
      {observation.isError && <ReadError error={observation.error} />}
      {observation.isSuccess && review && (
        <ContextEvidence
          payload={observation.data.observation.payload}
          usage={detail.explanation?.usage}
          headline={review.headline}
          reason={review.explanation}
          unavailable={
            BigInt(observation.data.position) > BigInt(through) ||
            observation.data.observation.payload.kind !== "context_use"
          }
        />
      )}
    </section>
  );
}

function ContextEvidence({
  payload,
  usage,
  unavailable,
  headline,
  reason,
}: {
  payload: Event["observation"]["payload"];
  usage?: UsagePublication | null | undefined;
  unavailable: boolean;
  headline: string;
  reason: string;
}) {
  if (unavailable || payload.kind !== "context_use") {
    return <Unknown>The checked model request is unavailable.</Unknown>;
  }
  const request = currentRequest(payload);
  return (
    <Concern
      headline={headline}
      reason={reason}
      source={
        <EvidenceSource label="Current Request">
          {request ? (
            <ContextQuote
              text={request}
              highlight={usage?.request_excerpt ?? undefined}
            />
          ) : (
            <Unknown>The current request text is unavailable.</Unknown>
          )}
        </EvidenceSource>
      }
      memory={
        <EvidenceSource label="Submitted Memories">
          {payload.memories.length > 0 ? (
            payload.memories.map((memory, index) =>
              memory.injected.status === "available" ? (
                <ContextQuote
                  key={index}
                  text={memory.injected.text}
                  highlight={
                    usage?.memory_excerpts.find(
                      (excerpt) => excerpt.slot === index,
                    )?.text
                  }
                />
              ) : (
                <CapturedValue key={index} value={memory.injected} />
              ),
            )
          ) : (
            <Unknown>No memory fragments were submitted.</Unknown>
          )}
        </EvidenceSource>
      }
      missing={null}
    />
  );
}

function ContextQuote({
  text,
  highlight,
}: {
  text: string;
  highlight: string | undefined;
}) {
  let excerpt: FindingExcerpt | undefined;
  if (highlight) {
    const start = text.indexOf(highlight);
    if (start >= 0 && start === text.lastIndexOf(highlight)) {
      excerpt = {
        before: text.slice(0, start),
        highlight,
        after: text.slice(start + highlight.length),
        earlier: false,
        later: false,
      };
    }
  }
  return (
    <blockquote className="wrap-anywhere whitespace-pre-wrap">
      {excerpt ? <HighlightedText excerpt={excerpt} /> : <p>{text}</p>}
    </blockquote>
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
