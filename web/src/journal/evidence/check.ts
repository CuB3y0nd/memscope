import { z } from "zod";
import { eventReference } from "./references";
import { journalPosition, producerSequence, taskResult } from "./schema";

/** An immutable independent check of one observed task result. */
export const checkResult = z.object({
  check_id: z.uuid(),
  rule_id: z.uuid(),
  rule_name: z.string().min(1),
  subject: eventReference,
  through: journalPosition,
  outcome: z.enum(["satisfied", "violated", "inconclusive", "not_applicable"]),
  requirements: z.array(z.boolean().nullable()),
  observed_outcome: taskResult.shape.outcome,
  sequence_read: z.boolean(),
  observed_sequence: producerSequence.nullable(),
  checked_at: z.iso.datetime({ offset: true }),
});

/** Authorized assessment and its recorded basis. */
export type CheckResult = z.infer<typeof checkResult>;
