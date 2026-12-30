import { z } from "zod";
import { eventReference, opaqueReference } from "./references.ts";
import { journalPosition } from "./schema.ts";

/** Evidence an operator can select for the Analyst's starting context. */
export const investigationEvidenceKind = z.enum([
  "stored_memory",
  "source_message",
  "previous_memory",
  "model_use",
]);

/** Additional fields can appear as citations after a scoped follow-up. */
export const linkedEvidenceKind = z.enum([
  ...investigationEvidenceKind.options,
  "extraction_summary",
  "extraction_recent_messages",
  "extraction_recent_memories",
  "extraction_existing_memories",
  "extraction_conversation",
  "extraction_date",
  "recall_slot",
  "task_input",
  "task_model_request",
  "task_answer",
  "repair_companion_memory",
  "repair_companion_source",
]);

/** Journal field reached during an Analyst investigation. */
export type LinkedEvidenceKind = z.infer<typeof linkedEvidenceKind>;

/** Approved context and preparation timing for a registered check revision. */
export const investigationSettings = z.strictObject({
  question: z.string().nullable().optional(),
  trigger: z.enum(["manual", "on_confirmed_violation"]),
  initial_evidence: z.array(investigationEvidenceKind).max(3),
});

/** Editable Analyst settings, independent of when the check runs. */
export type InvestigationSettings = z.infer<typeof investigationSettings>;

/** Option offered by the approved check's supported evidence profile. */
export type InvestigationEvidenceKind = z.infer<
  typeof investigationEvidenceKind
>;

const investigationTask = z.strictObject({
  result: eventReference,
  input: z.string().nullable(),
  recorded_at: z.iso.datetime({ offset: true }),
});

/** Exact preview of selected evidence with the availability of each relation. */
export const investigationPreview = z.strictObject({
  finding: z.strictObject({
    id: opaqueReference,
    revision: z.string().regex(/^[1-9][0-9]*$/),
  }),
  question: z.string(),
  through: journalPosition,
  prepared: z.boolean(),
  focused_task: investigationTask.nullable(),
  available_tasks: z.array(investigationTask).max(8),
  initial_evidence: z
    .array(
      z.strictObject({
        kind: linkedEvidenceKind,
        event: eventReference.nullable(),
        text: z.string().nullable(),
        truncated: z.boolean(),
      }),
    )
    .max(5),
});
