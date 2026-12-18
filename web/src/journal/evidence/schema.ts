import { z } from "zod";

/** Credential-free authentication evidence from the task start event. */
export const taskAuthentication = z.object({
  principal: z.object({ issuer: z.string(), subject: z.string() }),
  method: z.string(),
});

/** Authentication details accepted from an authorized Execution Hook. */
export type TaskAuthentication = z.infer<typeof taskAuthentication>;

/**
 * A Journal receipt position within PostgreSQL's nonnegative bigint range.
 *
 * Decode it as a canonical decimal string. JavaScript numbers cannot represent
 * every valid position exactly.
 */
export const journalPosition = z
  .string()
  .regex(/^(0|[1-9][0-9]{0,18})$/)
  .refine((value) => value.length < 19 || value <= "9223372036854775807");

/** Journal receipt timestamps use UTC to the second without an offset suffix. */
export const receivedAt = z.templateLiteral([
  z.iso.date(),
  " ",
  z.iso.time({ precision: 0 }),
]);

/** A Journal receipt is independent of task time and backend record times. */
export type ReceivedAt = z.infer<typeof receivedAt>;

/** A producer's exact sequence slot stored in the same bigint range. */
export const producerSequence = journalPosition;

/**
 * Bounded text and its evidence status at a capture boundary.
 *
 * Available and truncated evidence carries text as observed. Omitted and
 * unavailable evidence carries its status only.
 */
export const capturedText = z.discriminatedUnion("status", [
  z.object({ status: z.literal("available"), text: z.string() }),
  z.object({ status: z.literal("truncated"), text: z.string() }),
  z.object({ status: z.literal("not_captured") }),
  z.object({ status: z.literal("unavailable") }),
]);

/** Text evidence validated against the Journal response. */
export type CapturedText = z.infer<typeof capturedText>;

/** Reference time, with the exact input field supplying each value. */
export const businessTime = z.object({
  date: z.iso.date().optional(),
  instant: z.string().optional(),
  timezone: z.string().optional(),
  basis: z.object({
    source_id: z.string(),
    event_id: z.uuid(),
    fields: z.object({
      date: z.string().optional(),
      instant: z.string().optional(),
      timezone: z.string().optional(),
    }),
  }),
});

/** Extent of the producer's mapping for one actual request. */
export const mappingCoverage = z.enum(["complete", "partial", "unknown"]);

/**
 * Observed termination and the authorized fields captured with it.
 *
 * The outcome describes how the task ended. Correctness requires an
 * independent check.
 */
export const taskResult = z.object({
  outcome: z.enum(["completed", "failed", "cancelled"]),
  output: z.json(),
});

/** Validated terminal evidence from the Journal. */
export type TaskResult = z.infer<typeof taskResult>;

/** Timestamps reported by the backend for the captured record. */
export const nativeRecordTimes = z.object({
  created_at: z.string().min(1).max(35).optional(),
  updated_at: z.string().min(1).max(35).optional(),
});
