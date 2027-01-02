import { z } from "zod";

const recallPolicy = z.strictObject({
  top_k: z.int().nonnegative(),
  limit: z.int().nonnegative(),
});

/** Owner-published evidence for an isolated recall or context repair. */
export const usageRepair = z.strictObject({
  experiment_id: z.uuid(),
  request_id: z.string(),
  question: z.string(),
  original_answer: z.string(),
  expected_answer: z.string(),
  repaired_answer: z.string(),
  confirmation_question: z.string(),
  confirmation_answer: z.string(),
  original_recall: recallPolicy,
  repair_recall: recallPolicy,
});

/** Exact request and submitted-memory highlights approved by the reviewer. */
export const usagePublication = z.strictObject({
  request_excerpt: z.string().nullable(),
  memory_excerpts: z.array(
    z.strictObject({ slot: z.int().nonnegative(), text: z.string() }),
  ),
});

/** One recorded context experiment under an exact Finding revision. */
export type UsageRepair = z.infer<typeof usageRepair>;
/** Reviewer-approved highlights for the checked model context. */
export type UsagePublication = z.infer<typeof usagePublication>;
