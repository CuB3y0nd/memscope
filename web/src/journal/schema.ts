import { z } from "zod";

/** A canonical Journal position within PostgreSQL's nonnegative bigint range. */
export const journalPosition = z
  .string()
  .regex(/^(0|[1-9][0-9]{0,18})$/)
  .refine((value) => value.length < 19 || value <= "9223372036854775807");

/** Target-owned structured output displayed as recorded evidence. */
export const taskOutput = z.record(z.string(), z.json());

/** Timestamps reported by the backend for the captured record. */
export const nativeRecordTimes = z.object({
  created_at: z.string().min(1).max(35).optional(),
  updated_at: z.string().min(1).max(35).optional(),
});
