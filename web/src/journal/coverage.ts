import { z } from "zod";
import { journalPosition, producerSequence } from "./schema";

/** A source's retained gap reports at one Journal boundary. */
export const sourceCoverage = z.object({
  source_id: z.string(),
  through: journalPosition,
  status: z.enum(["partial", "unknown"]),
  gaps: z
    .array(
      z.object({
        position: journalPosition,
        report: z.object({
          gap_id: z.uuidv4(),
          producer_id: z.uuidv4(),
          producer_epoch: z.uuidv4(),
          first_sequence: producerSequence,
          last_sequence: producerSequence,
          reason: z.enum([
            "capture_failed",
            "queue_full",
            "acknowledgement_unconfirmed",
          ]),
          session_id: z.string().nullish(),
          run_id: z.string().nullish(),
        }),
      }),
    )
    .max(32),
  truncated: z.boolean(),
});
