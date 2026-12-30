import type { LinkedEvidenceKind } from "../journal/evidence/investigation";

/** Names for evidence choices and their previews in an investigation. */
export const investigationEvidenceLabels: Record<LinkedEvidenceKind, string> = {
  stored_memory: "Stored memory",
  source_message: "Original input",
  previous_memory: "Previous memory version",
  model_use: "Verified model use",
  extraction_summary: "Summary sent for extraction",
  extraction_recent_messages: "Earlier messages sent for extraction",
  extraction_recent_memories: "Previous extraction results",
  extraction_existing_memories: "Stored memories sent for extraction",
  extraction_conversation: "Conversation sent for extraction",
  extraction_date: "Extraction reference date",
  recall_slot: "Recalled memory",
  task_input: "Reported question",
  task_model_request: "Submitted model request",
  task_answer: "Recorded task answer",
  repair_companion_memory: "Companion memory",
  repair_companion_source: "Companion source message",
};
