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
  return (summary && reviewText(summary).headline) || findingTitle(subject);
}

/** Split a published headline from the supporting explanation, if both exist. */
export function reviewText(reason: string) {
  const [headline = "", ...lines] = reason.trim().split(/\r?\n/);
  return { headline, explanation: lines.join("\n").trim() || headline };
}
