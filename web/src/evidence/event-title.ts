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

/** Preview already visible recording content without assuming an application schema. */
export function eventPreview(
  payload: Event["observation"]["payload"],
): string | undefined {
  switch (payload.kind) {
    case "state_observed":
      return payload.members === undefined
        ? (payload.text ?? undefined)
        : `${payload.members.length.toLocaleString()} recorded memories`;
    case "mutation":
      return payload.text ?? undefined;
    case "task_started":
      return "text" in payload.input ? payload.input.text : undefined;
    case "task_result":
      return payload.output === null
        ? undefined
        : typeof payload.output === "string"
          ? payload.output
          : JSON.stringify(payload.output);
    case "retrieval":
      return payload.query;
    case "context_use":
      return `${payload.memories.length.toLocaleString()} recorded memory fragments`;
    default:
      return undefined;
  }
}
