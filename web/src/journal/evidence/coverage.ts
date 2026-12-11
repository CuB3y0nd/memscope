import { z } from "zod";
import { journalPosition, producerSequence } from "./schema";

/** The producer identity and sequence interval of an observed delivery report. */
const gapReport = z.object({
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
});

/** A source-wide report keeps any task or session supplied by the producer. */
const recordedGap = z.object({
  position: journalPosition,
  report: gapReport.extend({
    session_id: z.string().nullish(),
    run_id: z.string().nullish(),
  }),
});

/** Reported loss for a scope, distinct from unverified completeness. */
const sourceSummary = z.object({
  source_id: z.string(),
  status: z.enum(["partial", "unknown"]),
  truncated: z.boolean(),
});

/** A source's retained gap reports at one Journal boundary. */
export const sourceCoverage = sourceSummary.extend({
  through: journalPosition,
  gaps: z.array(recordedGap).max(32),
});

const runSourceCoverage = sourceSummary.extend({
  gaps: z
    .array(z.object({ position: journalPosition, report: gapReport }))
    .max(8),
});

/** Reports for the exact task and session across its two registered sources. */
export const runCoverage = z.object({
  through: journalPosition,
  sources: z.tuple([runSourceCoverage, runSourceCoverage]),
});
