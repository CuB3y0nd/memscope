import { z } from "zod";
import { checkReference } from "./check.ts";
import { recoveryEvidence } from "./experiment.ts";
import { eventReference, opaqueReference } from "./references.ts";
import { journalPosition } from "./schema.ts";

const revision = z.string().regex(/^[1-9][0-9]{0,18}$/);

const stopReason = z.enum([
  "no_proposal",
  "leading_question",
  "missing_control",
  "unsupported_task",
  "inconclusive",
  "task_review_inconclusive",
  "control_capture_incomplete",
  "treatment_capture_incomplete",
  "control_state_undetermined",
  "treatment_state_undetermined",
  "control_affected_answer_undetermined",
  "treatment_affected_answer_undetermined",
  "control_normal_answer_undetermined",
  "treatment_normal_answer_undetermined",
  "state_not_reproduced",
  "impact_not_reproduced",
  "baseline_failed",
  "state_not_fixed",
  "answer_not_fixed",
  "regression",
  "normal_task_use_unverified",
  "comparison_use_unverified",
  "execution_timed_out",
  "interrupted",
]);

const progress = z.discriminatedUnion("stage", [
  z.strictObject({
    stage: z.enum([
      "prepared",
      "investigating",
      "hypothesis_ready",
      "patch_proposed",
      "reviewing_tasks",
      "awaiting_comparison",
      "comparing",
      "evaluating",
    ]),
  }),
  z.strictObject({
    stage: z.literal("stopped"),
    reasons: z.array(stopReason).min(1),
  }),
]);

/** Public progress contains only closed outcomes. The private grading inputs stay local. */
export type InvestigationProgress = z.infer<typeof progress>;
/** A verified reason the proposed change could not advance. */
export type InvestigationStop = z.infer<typeof stopReason>;

const finding = z.strictObject({
  id: opaqueReference,
  revision,
  check_id: opaqueReference,
  check: checkReference,
  check_name: z.string(),
  subject_kind: z.string(),
  has_comparison: z.boolean(),
  investigation: progress.nullable(),
  subject: eventReference,
  through: journalPosition,
  checked_at: z.string(),
});

const repairAttempt = z.strictObject({
  experiment: z.uuid(),
  candidate: z.int().min(1).max(2),
  execution: z.int().min(1).max(3),
  stops: z.array(stopReason),
  evidence: recoveryEvidence.nullable(),
  verified: z.boolean(),
  revisable: z.boolean(),
});

/** Read one immutable Finding and whether its supporting check still applies. */
export const findingDetail = z.strictObject({
  finding,
  current: z.boolean(),
  repair_attempts: z.array(repairAttempt).max(3),
  transition: z
    .strictObject({
      notice: eventReference,
      prior_version_id: opaqueReference.nullable(),
    })
    .optional(),
  explanation: z
    .strictObject({
      reason: z.string(),
      write_excerpt: z.string().nullable(),
      source_excerpts: z
        .array(
          z.strictObject({ slot: z.int().nonnegative(), text: z.string() }),
        )
        .max(2),
      concerns: z
        .array(
          z.strictObject({
            headline: z.string().min(1),
            reason: z.string().min(1),
            write_excerpt: z.string().min(1),
            source_excerpt: z.strictObject({
              slot: z.int().nonnegative(),
              text: z.string().min(1),
            }),
            evidence_needed: z.string().min(1).nullable(),
          }),
        )
        .max(3)
        .optional(),
    })
    .nullable(),
});

/** A Finding and whether its check still applies in the current view. */
export type FindingDetail = z.infer<typeof findingDetail>;

const findingExcerpt = z.strictObject({
  before: z.string(),
  highlight: z.string().min(1),
  after: z.string(),
  earlier: z.boolean(),
  later: z.boolean(),
});

const conversationHighlight = z.strictObject({
  sha256: z.string().regex(/^[a-f0-9]{64}$/),
  byte_length: z.int().positive().max(262144),
  start: z.int().nonnegative().max(262144),
  text: z.string().min(1).max(512),
});

/** Exact reviewer selection tied to the byte-for-byte captured conversation. */
export type ConversationHighlight = z.infer<typeof conversationHighlight>;

/** Literal context and the exact extraction that owns approved highlights. */
export const findingEvidence = z
  .strictObject({
    extraction: eventReference,
    source: findingExcerpt.nullable(),
    memory: findingExcerpt.nullable(),
    conversation: conversationHighlight.nullable(),
  })
  .nullable();

/** A recorded excerpt with its verified highlight and actual clipping. */
export type FindingExcerpt = z.infer<typeof findingExcerpt>;

/** Read one verified model request linked to the reviewed memory version. */
export const findingMemoryUse = z
  .strictObject({ context: eventReference, through: journalPosition })
  .nullable();

/** The bounded list of currently applicable public violations. */
export const findingInbox = z.strictObject({
  findings: z.array(finding.extend({ summary: z.string().nullable() })).max(32),
  truncated: z.boolean(),
});

/** Current inbox row, including the approved public summary. */
export type FindingEntry = z.infer<typeof findingInbox>["findings"][number];

/** A deep link carries only the opaque Finding identity and its exact revision. */
export const findingSelection = z
  .string()
  .regex(/^[a-zA-Z0-9-]{1,128}\/[1-9][0-9]{0,18}$/);

/** Keep the revision paired with its ID when selecting or reopening a Finding. */
export function findingPath({
  id,
  revision,
}: Pick<z.infer<typeof finding>, "id" | "revision">) {
  return `${encodeURIComponent(id)}/${revision}`;
}
