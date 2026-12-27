import { Disclosure } from "../ui/disclosure";
import { EvidenceLink } from "../evidence/links";
import type { CheckPreview, EventRef } from "../journal/evidence/check";
import { capturedEvent } from "../journal/evidence/references";
import { Unknown } from "../ui/status";

function sameEvent(event: EventRef, other: EventRef | undefined) {
  return (
    event.source_id === other?.source_id && event.event_id === other.event_id
  );
}

type Field = CheckPreview["evidence"][number];

/** Human-readable labels for the original extraction slots. */
export function fieldLabel(role: string) {
  switch (role) {
    case "New Messages":
      return "Conversation input";
    case "Last k Messages":
      return "Recent messages";
    case "Recently Extracted Memories":
      return "Recently extracted memories";
    case "Existing Memories":
      return "Existing memories";
    case "Observation Date":
      return "Date supplied to the extractor";
    default:
      return role;
  }
}

function emptyInput({ text, role, truncated }: Field) {
  if (truncated || text === null) return false;
  if (role === "Summary" || role === "Last k Messages") return text === "";
  return (
    (role === "Recently Extracted Memories" || role === "Existing Memories") &&
    text === "[]"
  );
}

function rank(field: Field) {
  if (field.role === "Stored memory") return 0;
  return field.role === "New Messages" ? 1 : 2;
}

/** Keep the write next to the conversation, retaining original slot indices. */
export function writeFields(evidence: Field[]) {
  return evidence
    .filter((field) => !emptyInput(field))
    .sort((a, b) => rank(a) - rank(b));
}

/** Pair each write with its conversation while preserving positions within each role. */
export function EvidencePreview({
  preview,
  sourceCheck,
  showRequestCount,
}: {
  preview: CheckPreview;
  sourceCheck: boolean;
  showRequestCount: boolean;
}) {
  const { requests, evidence, through, subject } = preview;
  const fields = sourceCheck ? writeFields(evidence) : evidence;
  const empty = sourceCheck ? evidence.filter(emptyInput) : [];
  const occurrences = new Map<string, number>();
  for (const { role } of evidence) {
    occurrences.set(role, (occurrences.get(role) ?? 0) + 1);
  }
  return (
    <section className="detail-stack" aria-label="Check evidence preview">
      <div>
        <h3>Check evidence</h3>
        {sourceCheck && requests > 0 && (
          <p className="mt-1 max-w-[70ch] text-sm">
            Only the inputs to this write are compared with the stored memory.
          </p>
        )}
        {showRequestCount && (
          <p className="mt-1 text-sm text-muted">
            {requests === 0
              ? "No review request"
              : `${String(requests)} independent review ${requests === 1 ? "request" : "requests"}`}
          </p>
        )}
      </div>
      {preview.gaps.map((gap) => (
        <Unknown key={gap}>{gap}</Unknown>
      ))}
      {fields.length > 0 && (
        <ol className="max-h-96 divide-y divide-rule overflow-y-auto rounded-md border border-rule">
          {fields.map(
            ({ event, role, slot, text, truncated, bytes: size }, index) => (
              <li key={index} className="grid min-w-0 gap-1 px-3 py-2">
                <div className="flex flex-wrap items-baseline justify-between gap-1 text-sm">
                  <span className="font-semibold">
                    {fieldLabel(role)}
                    {(occurrences.get(role) ?? 0) > 1 &&
                      ` · Position ${String(slot + 1)}`}
                  </span>
                  {!sameEvent(event, fields[index - 1]?.event) && (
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
      {empty.length > 0 && (
        <Disclosure
          className="text-sm text-muted"
          label={
            <>
              {empty.length} empty extraction{" "}
              {empty.length === 1 ? "input" : "inputs"}
            </>
          }
        >
          <p className="mt-1">
            {empty.map((field) => fieldLabel(field.role)).join(" · ")}
          </p>
        </Disclosure>
      )}
    </section>
  );
}
