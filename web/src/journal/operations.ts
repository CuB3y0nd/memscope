import { z } from "zod";

const counter = z.string().regex(/^(0|[1-9][0-9]*)$/);
const credits = z.string().regex(/^(0|[1-9][0-9]*)(\.[0-9]+)?$/);

const identifier = z.string().regex(/^[A-Za-z0-9._/-]{1,128}$/);
const profile = z.strictObject({
  model: identifier,
  reasoning: z.union([identifier, z.literal("")]),
});

const accountModel = z.strictObject({
  model: identifier,
  label: z.string().min(1),
  efforts: z.array(identifier),
  default_effort: z.union([identifier, z.literal("")]),
});

/** One model choice and its reasoning options from the connected account. */
export type AccountModel = z.infer<typeof accountModel>;

/** One role's model and effort, stored together with its prospective budget. */
export type ModelProfile = z.infer<typeof profile>;

/** Preserve exact decimal credits and the revision the operator reviewed. */
export const budget = z
  .strictObject({
    revision: counter,
    allow_credits: z.boolean(),
    credit_limit: z.string().regex(/^(0|[1-9][0-9]{0,9})(\.[0-9]{1,6})?$/),
    unpriced_call_limit: z.int().min(0).max(64),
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
    "probe_review",
    "verification",
    "investigation",
    "control",
    "treatment",
    "recheck",
  ]),
  provider: z.enum(["local", "codex", "kimi"]),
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
  models: z.array(accountModel),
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
