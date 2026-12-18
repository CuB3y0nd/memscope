import { z } from "zod";
import { eventReference, opaqueReference } from "./references";
import { journalPosition } from "./schema";

/** A verified relationship the Analyst can follow from this exact Finding. */
export const investigationEvidenceKind = z.enum([
  "stored_memory",
  "source_message",
  "model_use",
]);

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

/** Exact preview of selected evidence with the availability of each relation. */
export const investigationPreview = z.strictObject({
  finding: z.strictObject({
    id: opaqueReference,
    revision: z.string().regex(/^[1-9][0-9]*$/),
  }),
  question: z.string(),
  through: journalPosition,
  prepared: z.boolean(),
  initial_evidence: z
    .array(
      z.strictObject({
        kind: investigationEvidenceKind,
        event: eventReference.nullable(),
        text: z.string().nullable(),
        truncated: z.boolean(),
      }),
    )
    .max(3),
});
