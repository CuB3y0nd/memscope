/** Title a Finding by the observed boundary that failed its independent check. */
export function findingTitle(subject: string): string {
  switch (subject) {
    case "state_observed":
      return "Stored memory conflicts with a rule";
    case "mutation":
      return "A memory write conflicts with a rule";
    case "retrieval":
      return "Recalled memory conflicts with a rule";
    case "context_use":
      return "Memory sent to the model conflicts with a rule";
    case "task_result":
      return "A task result conflicts with a rule";
    default:
      return "An observation conflicts with a rule";
  }
}

/** Use the reviewer's opening line as the concise title in the inbox. */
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
