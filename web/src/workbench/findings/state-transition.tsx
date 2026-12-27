import { skipToken, useQuery } from "@tanstack/react-query";
import { EvidenceLink } from "../../evidence/links";
import { HighlightedText } from "../../evidence/highlighted-text";
import { useObservation } from "../../evidence/observation";
import { readJournal } from "../../journal/client";
import type { FindingDetail } from "../../journal/evidence/finding";
import { version } from "../../journal/evidence/memory";
import {
  capturedEvent,
  capturedMemory,
} from "../../journal/evidence/references";
import { ReadError } from "../../ui/status";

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
  const updated = useObservation(
    finding.subject.source_id,
    finding.subject.event_id,
  );
  const before = previous.data?.text;
  const current = updated.data?.observation.payload;
  const after = current?.kind === "mutation" ? current.text : null;
  const input = notice.data?.observation.payload;
  const versionErrors = [previous.error, updated.error];
  const sources = explanation?.source_excerpts ?? [];
  const previousSelection = sources.find(({ slot }) => slot === 0)?.text;
  const noticeSelection = sources.find(
    ({ slot }) => slot === (prior === null ? 0 : 1),
  )?.text;

  return (
    <>
      <section
        className="finding-source"
        aria-labelledby="transition-evidence-title"
      >
        <h2 id="transition-evidence-title">
          {prior === null ? "What Was Recorded" : "What Changed"}
        </h2>
        <div
          className="evidence-quotes"
          data-layout={prior === null ? undefined : "columns"}
        >
          {prior !== null && (
            <figure>
              <figcaption>Previous Version</figcaption>
              <blockquote className="wrap-anywhere whitespace-pre-wrap">
                {typeof before === "string" ? (
                  <TransitionText text={before} selection={previousSelection} />
                ) : previous.isSuccess ? (
                  "Content unavailable."
                ) : null}
              </blockquote>
              <EvidenceLink reference={capturedMemory(prior)}>
                Open previous version
              </EvidenceLink>
            </figure>
          )}
          <figure>
            <figcaption>
              {prior === null ? "Initial Memory" : "Updated Memory"}
            </figcaption>
            <blockquote className="wrap-anywhere whitespace-pre-wrap">
              {typeof after === "string" ? (
                <TransitionText
                  text={after}
                  selection={explanation?.write_excerpt}
                />
              ) : updated.isSuccess ? (
                "Content unavailable."
              ) : null}
            </blockquote>
            <EvidenceLink
              reference={capturedEvent(
                finding.subject.source_id,
                finding.subject.event_id,
                finding.through,
              )}
            >
              {prior === null ? "Open write" : "Open update"}
            </EvidenceLink>
          </figure>
        </div>
        {versionErrors.map(
          (error, index) => error && <ReadError key={index} error={error} />,
        )}
      </section>
      <section className="finding-source" aria-labelledby="change-notice">
        <h2 id="change-notice">Change Notice</h2>
        <div className="evidence-quotes">
          <figure>
            {input?.kind === "task_started" &&
              input.input.status === "available" && (
                <blockquote className="wrap-anywhere whitespace-pre-wrap">
                  <TransitionText
                    text={input.input.text}
                    selection={noticeSelection}
                  />
                </blockquote>
              )}
            <EvidenceLink
              reference={capturedEvent(
                scope.notice.source_id,
                scope.notice.event_id,
                finding.through,
              )}
            >
              Open original notice
            </EvidenceLink>
          </figure>
        </div>
        {notice.error && <ReadError error={notice.error} />}
      </section>
    </>
  );
}

function TransitionText({
  text,
  selection,
}: {
  text: string;
  selection: string | null | undefined;
}) {
  const start = selection ? text.indexOf(selection) : -1;
  if (!selection || start < 0 || start !== text.lastIndexOf(selection))
    return text;
  return (
    <HighlightedText
      excerpt={{
        before: text.slice(0, start),
        highlight: selection,
        after: text.slice(start + selection.length),
        earlier: false,
        later: false,
      }}
    />
  );
}
