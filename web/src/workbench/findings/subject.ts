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
