import { EvidenceLink } from "../evidence/links";
import type { CheckPreview, EventRef } from "../journal/evidence/check";
import { capturedEvent } from "../journal/evidence/references";
import { Unknown } from "../ui/status";

function sameEvent(event: EventRef, other: EventRef | undefined) {
  return (
    event.source_id === other?.source_id && event.event_id === other.event_id
  );
}

/** Preserve the order of fields. Several fields can come from one actual recording. */
export function EvidencePreview({
  preview,
  sourceCheck,
}: {
  preview: CheckPreview;
  sourceCheck: boolean;
}) {
  const { review_bytes: bytes, requests, evidence, through, subject } = preview;
  const occurrences = new Map<string, number>();
  for (const { role } of evidence) {
    occurrences.set(role, (occurrences.get(role) ?? 0) + 1);
  }
  return (
    <section className="detail-stack" aria-label="Check evidence preview">
      <div>
        <h3>What this check would read</h3>
        {sourceCheck && requests > 0 && (
          <p className="mt-1 max-w-[70ch] text-sm">
            Only the inputs to this write are compared with the stored memory.
            An earlier message or memory is included if the extractor saw it.
            Other sessions are not searched.
          </p>
        )}
        <p className="mt-1 text-sm text-muted">
          {requests === 0
            ? "No review request"
            : `${String(requests)} independent review ${requests === 1 ? "request" : "requests"} · ${bytes.toLocaleString()} bytes of review text`}
        </p>
      </div>
      {preview.gaps.map((gap) => (
        <Unknown key={gap}>{gap}</Unknown>
      ))}
      {evidence.length > 0 && (
        <ol className="max-h-96 divide-y divide-rule overflow-y-auto rounded-md border border-rule">
          {evidence.map(
            ({ event, role, slot, text, truncated, bytes: size }, index) => (
              <li key={index} className="grid min-w-0 gap-1 px-3 py-2">
                <div className="flex flex-wrap items-baseline justify-between gap-1 text-sm">
                  <span className="font-semibold">
                    {role === "Last k Messages" ? "Recent messages" : role}
                    {(occurrences.get(role) ?? 0) > 1 &&
                      ` · Position ${String(slot + 1)}`}
                  </span>
                  {!sameEvent(event, evidence[index - 1]?.event) && (
                    <EvidenceLink
                      reference={capturedEvent(
                        event.source_id,
                        event.event_id,
                        through,
                      )}
                    >
                      {sourceCheck
                        ? sameEvent(event, subject)
                          ? "Open write"
                          : "Open extraction"
                        : "Inspect recording"}
                    </EvidenceLink>
                  )}
                </div>
                {text === null ? (
                  <p className="text-muted">
                    {truncated ? "Display limit reached." : "Text unavailable."}
                  </p>
                ) : (
                  <p className="whitespace-pre-wrap wrap-anywhere">
                    {text || "Empty."}
                  </p>
                )}
                {truncated && text !== null && (
                  <p className="text-sm text-muted">
                    Showing an excerpt. The full field contains{" "}
                    {size.toLocaleString()} bytes.
                  </p>
                )}
              </li>
            ),
          )}
        </ol>
      )}
    </section>
  );
}
