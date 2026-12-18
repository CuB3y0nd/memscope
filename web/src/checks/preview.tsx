import { EvidenceLink } from "../evidence/links";
import type { CheckPreview } from "../journal/evidence/check";
import { capturedEvent } from "../journal/evidence/references";
import { Unknown } from "../ui/status";

/** Show only allowed occurrences and blockers for this one proposed review. */
export function EvidencePreview({ preview }: { preview: CheckPreview }) {
  const { review_bytes: bytes, requests, evidence, through } = preview;
  return (
    <section className="detail-stack" aria-label="Check evidence preview">
      <div>
        <h3>What this check would read</h3>
        <p className="text-sm text-muted">
          {requests === 0
            ? "No review request"
            : `${String(requests)} independent review ${requests === 1 ? "request" : "requests"}`}
          {" · "}
          {bytes.toLocaleString()} bytes estimated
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
                    {role} · Position {slot + 1}
                  </span>
                  <span className="text-muted">
                    {size.toLocaleString()} bytes
                  </span>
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
                  <p className="text-sm text-muted">Showing an excerpt.</p>
                )}
                <span className="text-sm">
                  <EvidenceLink
                    reference={capturedEvent(
                      event.source_id,
                      event.event_id,
                      through,
                    )}
                  >
                    Inspect recording
                  </EvidenceLink>
                </span>
              </li>
            ),
          )}
        </ol>
      )}
    </section>
  );
}
