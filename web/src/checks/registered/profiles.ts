import type {
  CheckApproval,
  CheckTemplate,
} from "../../journal/evidence/check";

/** The observation the operator selects, independent of the Analyst trigger. */
export const recordingNames: Record<CheckApproval["subject_kind"], string> = {
  mutation: "memory writes",
  task_result: "task results",
  retrieval: "recalls",
  context_use: "model requests",
  state_observed: "state snapshots",
};

/** Describe what the profile reads without implying that it has been captured. */
export const profileEvidence: Record<CheckTemplate["preset"], string> = {
  source_fidelity:
    "One stored memory and the inputs its extractor received, including earlier messages and memories carried into that call. Other writes have their own checks.",
  task_completion:
    "The recorded task outcome. Completion alone cannot establish whether the answer was correct.",
  task_behavior:
    "The recorded task result and an independently approved reference for that task.",
  effective_state:
    "A recorded memory snapshot and independent facts applicable at that point in time.",
  recall_coverage:
    "The original positions returned by one search and the approved facts it should have returned.",
  context_coverage:
    "The memory fragments in one model request and the approved facts that should have reached it.",
};

/** Label the source without making a reader interpret deployment identifiers. */
export function sourceName(kind: CheckApproval["subject_kind"]) {
  return kind === "task_result" || kind === "context_use"
    ? "Agent execution"
    : "Memory backend";
}

/** Describe the effective trigger in the terms of this check's subject. */
export function triggerLabel(
  mode: CheckApproval["mode"],
  kind: CheckApproval["subject_kind"],
) {
  if (mode === "selected") return "When I select a recording";
  return `On matching ${kind === "mutation" ? "writes" : recordingNames[kind]} after approval`;
}
