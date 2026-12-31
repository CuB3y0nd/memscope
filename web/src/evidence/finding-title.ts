import type { CheckResult } from "../journal/evidence/check";

/** Title a Finding by the observed boundary that failed its independent check. */
export function findingTitle(subject: string): string {
  switch (subject) {
    case "state_observed":
      return "Stored memory failed an approved check";
    case "mutation":
      return "A memory write failed an approved check";
    case "retrieval":
      return "Recalled memory failed an approved check";
    case "context_use":
      return "Memory sent to the model failed an approved check";
    case "task_result":
      return "A task result failed an approved check";
    default:
      return "An observation failed an approved check";
  }
}

/** Use the opening line of the public review as the Finding's title. */
export function findingHeadline(
  subject: string,
  summary: string | null,
): string {
  return findingLabel(subject, summary).title;
}

/** Separate the inbox's grouped-review prefix from the display headline. */
export function findingLabel(subject: string, summary: string | null) {
  const reason = summary?.trim() ?? "";
  const group = /^([2-4]) concerns · /u.exec(reason);
  const title = reviewText(
    group ? reason.slice(group[0].length) : reason,
  ).headline;
  return {
    title: title || findingTitle(subject),
    concerns: group ? Number(group[1]) : 0,
  };
}

/** Mark a grouped review on the first line while retaining its primary wording. */
export function groupedReview(
  reason: string,
  additionalConcerns: number,
): string {
  return additionalConcerns
    ? `${String(additionalConcerns + 1)} concerns · ${reason}`
    : reason;
}

const sentences = new Intl.Segmenter(undefined, { granularity: "sentence" });

/** Preserve a supplied headline. For prose, use the first complete sentence.
 * Keep all remaining words in the explanation, including currency and dates.
 */
export function reviewText(reason: string) {
  const text = reason.trim();
  const firstLine = text.split(/\r?\n/, 1)[0] ?? "";
  const headline =
    firstLine.length < text.length
      ? firstLine
      : (sentences.segment(firstLine).containing(0)?.segment.trim() ??
        firstLine);
  return {
    headline,
    explanation: text.slice(headline.length).trim() || headline,
  };
}
/** Name a check without a verdict from its published note or evidence status. */
export function inconclusiveTitle(check: CheckResult): string {
  return (
    check.uncertainty?.headline ??
    (check.method === "local" ? "Evidence Incomplete" : "Review Undecided")
  );
}
