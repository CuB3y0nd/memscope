import { z } from "zod";

const counter = z.string().regex(/^(0|[1-9][0-9]*)$/);
const credits = z.string().regex(/^(0|[1-9][0-9]*)(\.[0-9]+)?$/);

/** Named subscription models available in the local operations plan. */
export const models = {
  "gpt-6.1-terra": "GPT-6.1 Terra",
  "gpt-6-luna": "GPT-6 Luna",
  "gpt-6.1-sol": "GPT-6.1 Sol",
  "gpt-6.2-sol": "GPT-6.2 Sol",
};
const profile = z.strictObject({
  model: z.enum(["gpt-6.1-terra", "gpt-6-luna", "gpt-6.1-sol", "gpt-6.2-sol"]),
  reasoning: z.enum(["low", "medium", "high", "xhigh"]),
});

/** One role's model and effort, stored together with its prospective budget. */
export type ModelProfile = z.infer<typeof profile>;

/** Preserve exact decimal credits and the revision the operator reviewed. */
export const budget = z
  .strictObject({
    revision: counter,
    allow_credits: z.boolean(),
    credit_limit: z.string().regex(/^(0|[1-9][0-9]{0,9})(\.[0-9]{1,6})?$/),
    deadline_seconds: z.int().min(1).max(900),
    analyst: profile,
    reviewer: profile,
  })
  .refine(
    ({ allow_credits, credit_limit }) =>
      !allow_credits || /[1-9]/.test(credit_limit),
    { path: ["credit_limit"] },
  );

/** Changes to an operator budget use the same shape as the saved budget. */
export type Budget = z.infer<typeof budget>;

const usage = z.strictObject({
  purpose: z.enum([
    "review",
    "screening",
    "verification",
    "investigation",
    "control",
    "treatment",
    "recheck",
  ]),
  provider: z.enum(["local", "codex"]),
  model: z.string(),
  attempts: counter,
  failed: counter,
  incomplete: counter,
  input_tokens: counter,
  cached_input_tokens: counter,
  output_tokens: counter,
  elapsed_ms: counter,
  estimated_credits: credits.nullable(),
  charged_credits: credits.nullable(),
});

/** Aggregate operator activity only. Missing receipts have no known charge. */
export const operations = z.strictObject({
  budget,
  online: z.enum([
    "manual_only",
    "estimated",
    "paused",
    "pending_receipt",
    "limit_reached",
  ]),
  included_quota: z.literal("unknown"),
  usage: z.array(usage),
  checks: z.strictObject({
    pending: counter,
    oldest_seconds: counter.nullable(),
    inconclusive: counter,
  }),
});

/** Server-reported usage by purpose, provider and model. */
export type Operations = z.infer<typeof operations>;
