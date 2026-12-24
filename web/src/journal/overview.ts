import { z } from "zod";
import { findingInbox } from "./evidence/finding";
import { repairState, verificationOutcome } from "./evidence/experiment";
import { findingMemoryUse } from "./evidence/finding";
import { opaqueReference } from "./evidence/references";
import { journalPosition } from "./evidence/schema";

const count = z.string().regex(/^(0|[1-9][0-9]*)$/);
const decimal = z.string().regex(/^(0|[1-9][0-9]*)(\.[0-9]+)?$/);

const day = z.strictObject({
  date: z.iso.date(),
  satisfied: count,
  violated: count,
  inconclusive: count,
});

/** A calendar-day bucket of recorded public check outcomes. */
export type CheckDay = z.infer<typeof day>;

const usageDay = z.strictObject({
  date: z.iso.date(),
  analyst_credits: decimal,
  review_credits: decimal,
  analyst_usd: decimal.nullable(),
  review_usd: decimal.nullable(),
  attempts: count,
  unpriced_attempts: count,
  unpriced_usd_attempts: count,
});

const usageGroup = z.strictObject({
  attempts: count,
  unpriced_attempts: count,
  unconfirmed_charges: count,
  incomplete_tokens: count,
  input_tokens: count,
  cached_input_tokens: count,
  output_tokens: count,
  timed_attempts: count,
  median_elapsed_ms: count.nullable(),
});

const usage = z.strictObject({
  days: z.array(usageDay).min(7).max(30),
  analyst: usageGroup,
  review: usageGroup,
  estimated_credits: decimal,
  reference_usd: decimal.nullable(),
  unpriced_usd_attempts: count,
  charged_credits: decimal,
});

/** Online diagnostic usage for the selected Overview period. */
export type CodexUsage = z.infer<typeof usage>;

/** Current work and recorded outcomes within the same authorized snapshot. */
export const overview = z.strictObject({
  open_findings: count,
  used_findings: count,
  awaiting_approval: count,
  pending_checks: count,
  oldest_seconds: count.nullable(),
  capture_gaps_reported: z.boolean(),
  priority: z
    .array(
      z.strictObject({
        entry: findingInbox.shape.findings.element,
        verified_use: z.boolean(),
        awaiting_approval: z.boolean(),
        comparison: z
          .strictObject({
            outcome: verificationOutcome,
            repair: repairState.nullable(),
            declined: z.boolean(),
          })
          .nullable(),
      }),
    )
    .max(5),
  days: z.array(day).min(7).max(30),
  usage,
  use_timing: z
    .array(
      z.strictObject({
        finding: z.strictObject({
          id: opaqueReference,
          revision: journalPosition,
        }),
        summary: z.string().nullable(),
        subject_kind: z.string(),
        evidence: findingMemoryUse.unwrap(),
        seconds: z.string().regex(/^(0|-?[1-9][0-9]*)$/),
      }),
    )
    .max(5),
});

/** Validate the public dashboard before updating counts or evidence links. */
export type OverviewData = z.infer<typeof overview>;

/** Exact check references behind one day of the trend. */
export const dailyChecks = z.strictObject({
  checks: z
    .array(
      z.strictObject({
        id: opaqueReference,
        name: z.string(),
        subject_kind: z.string(),
        preview: z.string().nullable(),
        checked_at: z.iso.datetime(),
        outcome: z.enum(["satisfied", "violated", "inconclusive"]),
      }),
    )
    .max(24),
  next: opaqueReference.nullable(),
});
