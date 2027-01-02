import { z } from "zod";

const recallPolicy = z.strictObject({
  top_k: z.int().nonnegative(),
  limit: z.int().nonnegative(),
});

const contextRepair = z.strictObject({
  experiment_id: z.uuid(),
  request_id: z.string(),
  question: z.string(),
  original_answer: z.string(),
  expected_answer: z.string(),
  original_recall: recallPolicy,
  repair_recall: recallPolicy,
  state: z.enum([
    "awaiting_decision",
    "approved",
    "declined",
    "running",
    "complete",
    "failed",
  ]),
  repaired_answer: z.string().nullable(),
  detail: z.string().nullable(),
});

/** Registered context experiments under one exact Finding. */
export const contextRepairList = z.strictObject({
  experiments: z.array(contextRepair),
});

/** One isolated recall experiment and its actual execution state. */
export type ContextRepair = z.infer<typeof contextRepair>;
/** Experiment list returned by the context-repair API. */
export type ContextRepairList = z.infer<typeof contextRepairList>;
