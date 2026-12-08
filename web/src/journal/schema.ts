import { z } from "zod";

/** A canonical Journal position within PostgreSQL's nonnegative bigint range. */
export const journalPosition = z
  .string()
  .regex(/^(0|[1-9][0-9]{0,18})$/)
  .refine((value) => value.length < 19 || value <= "9223372036854775807");

/** Bounded text and its evidence status at a capture boundary. */
export const capturedText = z.discriminatedUnion("status", [
  z.object({ status: z.literal("available"), text: z.string() }),
  z.object({ status: z.literal("truncated"), text: z.string() }),
  z.object({ status: z.literal("not_captured") }),
  z.object({ status: z.literal("unavailable") }),
]);

/** Text evidence validated against the Journal response. */
export type CapturedText = z.infer<typeof capturedText>;

/** Target-owned structured output displayed as recorded evidence. */
const taskOutput = z.record(z.string(), z.json());

/** Task termination and the authorized fields captured with it. */
export const taskResult = z.object({
  outcome: z.enum(["completed", "failed", "cancelled"]),
  model: z.string().nullable(),
  output: taskOutput.nullable(),
});

/** Validated terminal evidence from the Journal. */
export type TaskResult = z.infer<typeof taskResult>;

/** Timestamps reported by the backend for the captured record. */
export const nativeRecordTimes = z.object({
  created_at: z.string().min(1).max(35).optional(),
  updated_at: z.string().min(1).max(35).optional(),
});
