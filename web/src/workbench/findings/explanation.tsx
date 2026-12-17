import type { FindingDetail } from "../../journal/evidence/finding";
import { Loading, ReadError, Unknown } from "../../ui/status";
import { useFindingObservation } from "./observation";
import { reviewText } from "./subject";

const highlight = "rounded-sm px-0.5";

/** Show the flagged write on the first screen without opening the Inspector. */
export function FindingWrite({ detail }: { detail: FindingDetail }) {
  const { subject, through } = detail.finding;
  const observation = useFindingObservation(
    subject.source_id,
    subject.event_id,
  );
  if (observation.isPending)
    return <Loading>Reading the checked write…</Loading>;
  if (observation.isError) return <ReadError error={observation.error} />;
  const { payload } = observation.data.observation;
  if (payload.kind !== "mutation" || payload.change !== "write") return null;
  if (
    payload.text === null ||
    BigInt(observation.data.position) > BigInt(through)
  ) {
    return <Unknown>The checked memory text is unavailable.</Unknown>;
  }
  return (
    <CheckedWrite
      text={payload.text}
      excerpt={detail.explanation?.write_excerpt}
    />
  );
}

/** Highlight exactly the published span or identify the whole checked write. */
export function CheckedWrite({
  text,
  excerpt,
}: {
  text: string;
  excerpt: string | undefined | null;
}) {
  const position = excerpt ? text.indexOf(excerpt) : -1;
  return (
    <div className="grid gap-1 border-s-2 border-rule ps-3">
      <p className="text-sm font-medium">
        Recorded memory flagged by this check
      </p>
      <p className="wrap-anywhere whitespace-pre-wrap">
        {excerpt && position >= 0 ? (
          <>
            {text.slice(0, position)}
            <mark className={highlight}>{excerpt}</mark>
            {text.slice(position + excerpt.length)}
          </>
        ) : (
          <mark className={highlight}>{text}</mark>
        )}
      </p>
    </div>
  );
}

/** Place the approved reason and original quotation next to the finding. */
export function FindingExplanation({ detail }: { detail: FindingDetail }) {
  const { explanation, finding } = detail;
  if (!explanation && finding.subject_kind !== "mutation") return null;
  return (
    <section className="detail-stack" aria-label="Why this was flagged">
      <h3>Why this was flagged</h3>
      {explanation ? (
        <>
          <p className="max-w-[75ch] wrap-anywhere whitespace-pre-line">
            {reviewText(explanation.reason).explanation}
          </p>
          {explanation.source_excerpt && (
            <blockquote className="grid gap-1 border-s-2 border-rule ps-3">
              <p className="text-sm font-medium">Original input excerpt</p>
              <p className="wrap-anywhere whitespace-pre-wrap">
                <mark className={highlight}>
                  {explanation.source_excerpt.text}
                </mark>
              </p>
            </blockquote>
          )}
        </>
      ) : (
        <Unknown>
          No publishable reviewer explanation is available for this check.
        </Unknown>
      )}
    </section>
  );
}
