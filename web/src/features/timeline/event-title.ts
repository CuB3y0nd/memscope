import type { Event } from "./schema";

/** Name the exact observation opened from a Timeline entry. */
export function eventTitle({ observation: { payload } }: Event): string {
  return {
    operation: "Memory extraction",
    mutation:
      payload.kind === "mutation" && payload.change === "delete"
        ? "Deletion recorded"
        : "Memory written",
    state_observed: "Verified snapshot",
    retrieval: "Memory recalled",
    capture_gap: "Capture gap",
    task_started: "Task started",
    context_use: "Model context recorded",
    task_result: "Task result recorded",
  }[payload.kind];
}
