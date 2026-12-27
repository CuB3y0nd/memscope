import { z } from "zod";
import {
  EvidenceQuote,
  HighlightedText,
} from "../../evidence/highlighted-text";
import { reviewText } from "../../evidence/finding-title";
import { useObservation } from "../../evidence/observation";
import { CapturedValue } from "../../evidence/inspector/content";
import type { Event } from "../../journal/evidence/event";
import type { FindingExcerpt } from "../../journal/evidence/finding";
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
  const isContext = finding.subject_kind === "context_use";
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
        {rationale ? (
          <p className="finding-rationale">{rationale}</p>
        ) : (
          <p className="text-muted">No review explanation was published.</p>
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
      {isContext && <ContextComparison detail={detail} />}
    </>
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
  return (
    <section className="finding-source" aria-labelledby="finding-source">
      <h3 id="finding-source">Source and Memory</h3>
      {observation.isPending && (
        <Loading>Reading the checked model request…</Loading>
      )}
      {observation.isError && <ReadError error={observation.error} />}
      {observation.isSuccess && (
        <ContextEvidence
          payload={observation.data.observation.payload}
          usage={detail.explanation?.usage}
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
}: {
  payload: Event["observation"]["payload"];
  usage?:
    | {
        request_excerpt: string | null;
        memory_excerpts: { slot: number; text: string }[];
      }
    | null
    | undefined;
  unavailable: boolean;
}) {
  if (unavailable || payload.kind !== "context_use") {
    return <Unknown>The checked model request is unavailable.</Unknown>;
  }
  const request = currentRequest(payload);
  return (
    <div className="evidence-quotes" data-layout="columns">
      <figure>
        <figcaption>Current Request</figcaption>
        {request ? (
          <ContextQuote
            text={request}
            highlight={usage?.request_excerpt ?? undefined}
          />
        ) : (
          <Unknown>The current request text is unavailable.</Unknown>
        )}
      </figure>
      <figure>
        <figcaption>Submitted Memories</figcaption>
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
      </figure>
    </div>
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
