import type { Event } from "../journal/evidence/event";

/** A human-readable label for the actual operation recorded in the Journal. */
export function eventTitle(payload: Event["observation"]["payload"]): string {
  switch (payload.kind) {
    case "operation":
      if (payload.name === "memory")
        return `Memory ${payload.inputs.action} ${payload.status}`;
      return payload.name === "extract" ? "Memory extraction" : "Tool called";
    case "mutation":
      return payload.change === "delete" ? "Deletion recorded" : "Memory write";
    case "state_observed":
      return "Verified snapshot";
    case "retrieval":
      return "Native recall";
    case "task_started":
      return "Task started";
    case "context_use":
      return "Model context recorded";
    case "task_result":
      return "Task result recorded";
  }
}
