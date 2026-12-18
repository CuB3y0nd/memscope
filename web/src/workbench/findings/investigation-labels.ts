import type { InvestigationEvidenceKind } from "../../journal/evidence/investigation";

/** Names for evidence choices and their previews in an investigation. */
export const investigationEvidenceLabels: Record<
  InvestigationEvidenceKind,
  string
> = {
  stored_memory: "Stored memory",
  source_message: "Reviewed source message",
  model_use: "Verified model use",
};
