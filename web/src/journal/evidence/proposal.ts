import { z } from "zod";
import { comparisonReference, patchEdit } from "./experiment.ts";
import { linkedEvidenceKind } from "./investigation.ts";
import { eventReference, opaqueReference } from "./references.ts";
import { journalPosition } from "./schema.ts";

/** Cited fields come from one recording, the public review or a specific comparison. */
const origin = z.discriminatedUnion("kind", [
  z.strictObject({
    kind: z.literal("recording"),
    field: linkedEvidenceKind,
    event: eventReference,
    slot: z.int().nonnegative().nullable(),
    received_at: z.iso.datetime(),
  }),
  z.strictObject({
    kind: z.literal("repair_companion"),
    field: z.enum(["repair_companion_memory", "repair_companion_source"]),
    experiment: z.uuid(),
    recall_position: z.int().nonnegative(),
    event: eventReference,
    source_offset: z.int().nonnegative().nullable(),
  }),
  z.strictObject({ kind: z.literal("review") }),
  z.strictObject({
    kind: z.literal("comparison"),
    reference: comparisonReference,
    part: z.enum([
      "outcome",
      "original_memory",
      "replacement_memory",
      "affected_task",
      "original_answer",
      "corrected_answer",
      "normal_task",
      "normal_original_answer",
      "normal_corrected_answer",
    ]),
  }),
]);

const citation = z
  .strictObject({
    origin,
    start: z.int().nonnegative(),
    end: z.int().positive(),
  })
  .refine(({ start, end }) => start < end);

/** An Analyst suggestion carries no job identity, approval or execution grant. */
export const analystProposal = z.strictObject({
  through: journalPosition,
  hypothesis: z.string().min(1),
  affected_task: z.string().min(1),
  normal_task: z.string().min(1),
  prediction: z.string().min(1),
  replacement: z.string().min(1).nullable(),
  edits: z.array(patchEdit).max(8).optional(),
  related_edits: z
    .array(
      z.strictObject({
        subject: eventReference,
        finding: z.strictObject({
          id: opaqueReference,
          revision: comparisonReference.shape.revision,
        }),
        replacement: z.string().min(1).max(4096),
      }),
    )
    .max(3)
    .optional(),
  citations: z.array(citation).min(1),
});

/** A published suggestion and the evidence it cites. */
export type AnalystProposal = z.infer<typeof analystProposal>;

/** Repeated passages in the same record share one navigation destination. */
export type ProposalOrigin = z.infer<typeof origin>;
