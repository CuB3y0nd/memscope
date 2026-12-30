import { skipToken, useQuery } from "@tanstack/react-query";
import { Fragment } from "react";
import { EvidenceLink } from "../../evidence/links";
import { useObservation } from "../../evidence/observation";
import { readJournal } from "../../journal/client";
import type { FindingDetail } from "../../journal/evidence/finding";
import { version } from "../../journal/evidence/memory";
import {
  capturedEvent,
  capturedMemory,
} from "../../journal/evidence/references";
import { Loading, ReadError, Unknown } from "../../ui/status";
import { EvidenceComparison, EvidenceSource } from "./evidence-comparison";

/** Read the exact notice and version bodies used for this check. */
export function StateTransitionEvidence({
  finding,
  scope,
  explanation,
}: {
  finding: FindingDetail["finding"];
  scope: NonNullable<FindingDetail["transition"]>;
  explanation: FindingDetail["explanation"];
}) {
  const prior = scope.prior_version_id;
  const previous = useQuery({
    queryKey: ["memory-history", prior],
    queryFn:
      prior === null
        ? skipToken
        : ({ signal }) =>
            readJournal(
              `memory-versions/${encodeURIComponent(prior)}`,
              version,
              signal,
            ),
  });
  const notice = useObservation(scope.notice.source_id, scope.notice.event_id);
  const write = useObservation(
    finding.subject.source_id,
    finding.subject.event_id,
  );
  const current = write.data?.observation.payload;
  const flaggedText =
    write.data &&
    BigInt(write.data.position) <= BigInt(finding.through) &&
    current?.kind === "mutation" &&
    current.change === "write"
      ? current.text
      : null;
  const input = notice.data?.observation.payload;
  const noticeText =
    notice.data &&
    BigInt(notice.data.position) <= BigInt(finding.through) &&
    input?.kind === "task_started" &&
    input.input.status === "available"
      ? input.input.text
      : null;
  const sources = explanation?.source_excerpts ?? [];
  const selectionsAt = (index: number) =>
    sources.filter(({ slot }) => slot === index).map(({ text }) => text);

  return (
    <section className="finding-source" aria-labelledby="finding-source">
      <h2 id="finding-source">Evidence</h2>
      <EvidenceComparison
        memory={
          <>
            <TransitionQuote
              text={flaggedText}
              selections={
                explanation?.write_excerpt ? [explanation.write_excerpt] : []
              }
              pending={write.isPending}
              error={write.error}
            />
            <div className="flex flex-wrap gap-x-4 gap-y-1">
              {!scope.replacement_version_id && (
                <EvidenceLink
                  reference={capturedEvent(
                    finding.subject.source_id,
                    finding.subject.event_id,
                    finding.through,
                  )}
                >
                  Open recorded write
                </EvidenceLink>
              )}
              {scope.original_notice && (
                <EvidenceLink
                  reference={capturedEvent(
                    scope.original_notice.source_id,
                    scope.original_notice.event_id,
                    finding.through,
                  )}
                >
                  Open original source
                </EvidenceLink>
              )}
            </div>
          </>
        }
      >
        <EvidenceSource label="Change Notice">
          <TransitionQuote
            text={noticeText}
            selections={selectionsAt(prior === null ? 0 : 1)}
            pending={notice.isPending}
            error={notice.error}
          />
          <EvidenceLink
            reference={capturedEvent(
              scope.notice.source_id,
              scope.notice.event_id,
              finding.through,
            )}
          >
            Open change notice
          </EvidenceLink>
        </EvidenceSource>
        {prior !== null && (
          <EvidenceSource label="Previous Version">
            <TransitionQuote
              text={previous.data?.text ?? null}
              selections={selectionsAt(0)}
              pending={previous.isPending}
              error={previous.error}
            />
            <EvidenceLink reference={capturedMemory(prior)}>
              Open previous version
            </EvidenceLink>
          </EvidenceSource>
        )}
      </EvidenceComparison>
    </section>
  );
}

function TransitionQuote({
  text,
  selections,
  pending,
  error,
}: {
  text: string | null;
  selections: string[];
  pending: boolean;
  error: Error | null;
}) {
  if (pending) return <Loading>Reading the recorded evidence…</Loading>;
  if (error) return <ReadError error={error} />;
  if (text === null)
    return <Unknown>The recorded text is unavailable.</Unknown>;
  return (
    <blockquote className="wrap-anywhere whitespace-pre-wrap">
      <TransitionText text={text} selections={selections} />
    </blockquote>
  );
}

function TransitionText({
  text,
  selections,
}: {
  text: string;
  selections: string[];
}) {
  const ranges = selections
    .flatMap((selection) => {
      const start = text.indexOf(selection);
      return selection && start >= 0 && start === text.lastIndexOf(selection)
        ? [{ start, end: start + selection.length }]
        : [];
    })
    .sort((a, b) => a.start - b.start);
  const merged: typeof ranges = [];
  for (const range of ranges) {
    const previous = merged.at(-1);
    if (previous && range.start < previous.end) {
      previous.end = Math.max(previous.end, range.end);
    } else {
      merged.push(range);
    }
  }
  const context = merged.map(({ start }, index) =>
    text.slice(merged[index - 1]?.end ?? 0, start),
  );
  const tail = text.slice(merged.at(-1)?.end ?? 0);
  if (!/[\p{L}\p{N}]/u.test(context.join("") + tail)) return text;
  return (
    <>
      {merged.map(({ start, end }, index) => (
        <Fragment key={start}>
          {context[index]}
          <mark>{text.slice(start, end)}</mark>
        </Fragment>
      ))}
      {tail}
    </>
  );
}
