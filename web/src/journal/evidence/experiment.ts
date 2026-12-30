import { z } from "zod";
import { checkResult, registeredDefinition, checkReference } from "./check.ts";
import { eventReference, opaqueReference } from "./references.ts";
import { journalPosition, taskResult } from "./schema.ts";

const outcome = checkResult.shape.outcome;

const experimentCheck = z.strictObject({
  check_id: opaqueReference,
  check: checkReference,
  check_name: z.string(),
  explanation: registeredDefinition,
  observed: z.discriminatedUnion("kind", [
    z.strictObject({
      kind: z.literal("memory_snapshot"),
      memories: z.int().nonnegative(),
    }),
    z.strictObject({
      kind: z.literal("task_result"),
      outcome: taskResult.shape.outcome,
    }),
  ]),
  through: journalPosition,
  expected: outcome,
  actual: outcome,
  gaps: z.array(z.string()),
});

const experimentArm = z.strictObject({
  state: experimentCheck,
  behavior: experimentCheck,
  regression: experimentCheck.nullable(),
  capture_gaps: z.array(z.string()),
});

const reviewedText = z.string().min(1).max(8192);
const comparedAnswers = z.strictObject({
  task: reviewedText,
  original: reviewedText,
  corrected: reviewedText,
});

const submittedMemory = z.strictObject({
  recall_position: z.int().min(0).max(19),
  text: z
    .string()
    .min(1)
    .max(16 * 1024),
  edited: z.boolean(),
  shared_excerpt: z.string().min(1).max(96).optional(),
});

const answerInput = z
  .strictObject({
    retrieved: z.int().min(1).max(20),
    submitted: z.array(submittedMemory).min(1).max(20),
    review: z
      .strictObject({
        kind: z.enum([
          "unsupported_claim",
          "contradiction",
          "missing_qualification",
        ]),
        excerpt: z.string().min(1).max(240),
      })
      .optional(),
  })
  .refine(({ submitted, retrieved, review }) => {
    const marked = submitted.filter(({ shared_excerpt }) => shared_excerpt);
    const edited = submitted.filter((memory) => memory.edited).length;
    if (marked.length > 1 || edited < 1 || edited > 4) return false;
    return submitted.every(
      ({ recall_position, text, shared_excerpt }, index) =>
        recall_position < retrieved &&
        recall_position > (submitted[index - 1]?.recall_position ?? -1) &&
        (!shared_excerpt ||
          (review?.excerpt.includes(shared_excerpt) &&
            uniqueExcerpt(text, shared_excerpt))),
    );
  });

const answerTrace = z.strictObject({
  original: answerInput,
  corrected: answerInput,
});

function uniqueExcerpt(body: string, excerpt: string) {
  const start = body.indexOf(excerpt);
  return start >= 0 && body.lastIndexOf(excerpt) === start;
}

/** A literal change and the concerns it covers on the same recorded memory. */
export const patchEdit = z.strictObject({
  before: z.string().min(1),
  after: z.string(),
  concerns: z.array(z.int().min(0).max(3)).min(1).max(4),
});

/** Owner-released text and matched answers from two verified captures. */
export const recoveryEvidence = z
  .strictObject({
    original_memory: reviewedText,
    replacement_memory: reviewedText,
    edits: z.array(patchEdit).max(8).optional(),
    related_changes: z
      .array(
        z.strictObject({
          subject: eventReference,
          original_memory: reviewedText,
          replacement_memory: reviewedText,
        }),
      )
      .max(4)
      .optional(),
    affected: comparedAnswers,
    normal: comparedAnswers,
    answer_trace: answerTrace.optional(),
  })
  .refine(
    ({
      affected,
      answer_trace,
      original_memory,
      replacement_memory,
      related_changes,
    }) => {
      const changes = related_changes ?? [];
      const identities = new Set(
        changes.map(({ subject }) => JSON.stringify(subject)),
      );
      const total =
        changes.length + Number(original_memory !== replacement_memory);
      return (
        total >= 1 &&
        total <= 4 &&
        identities.size === changes.length &&
        changes.every(
          (change) => change.original_memory !== change.replacement_memory,
        ) &&
        (!answer_trace ||
          (["original", "corrected"] as const).every((copy) => {
            const review = answer_trace[copy].review;
            const submittedChanges = answer_trace[copy].submitted.filter(
              ({ edited }) => edited,
            );
            return (
              submittedChanges.length === total &&
              (!review || uniqueExcerpt(affected[copy], review.excerpt))
            );
          }))
      );
    },
  );

/** Workflow state of an authorized native repair. */
export const repairState = z.enum([
  "approved",
  "expired",
  "stale",
  "applying",
  "rejected",
  "partial",
  "unknown",
  "committed",
  "rechecking",
  "recheck_unavailable",
  "verified",
  "failed",
]);

const repairApproval = z
  .strictObject({
    target_label: z.string(),
    expires_at: z.string().regex(/^[1-9][0-9]{0,11}$/),
    state: repairState,
    recheck: z
      .strictObject({
        state: outcome,
        behavior: outcome,
        regression: outcome,
        capture_complete: z.boolean(),
        state_scope_invalid: z.literal(true).optional(),
      })
      .optional(),
  })
  .refine(({ state, recheck }) => {
    if (!recheck) return state !== "verified" && state !== "failed";
    if (recheck.state_scope_invalid && recheck.state !== "inconclusive")
      return false;
    const complete =
      recheck.capture_complete &&
      recheck.state === "satisfied" &&
      recheck.behavior === "satisfied" &&
      recheck.regression === "satisfied";
    return state === (complete ? "verified" : "failed");
  });

/** Exact owner-published comparison under a Finding. */
export const comparisonReference = z.strictObject({
  id: z.uuid(),
  revision: z.string().regex(/^[1-9][0-9]{0,18}$/),
});

/** Recorded decision for an isolated comparison. */
export const verificationOutcome = z.enum([
  "passed",
  "state_correction_verified",
  "control_not_reproduced",
  "not_met",
  "inconclusive",
]);

/** Both verified scopes qualify the sealed memory edit for approval. */
export function qualifiesRepair(outcome: z.infer<typeof verificationOutcome>) {
  return outcome === "passed" || outcome === "state_correction_verified";
}

const comparison = z.strictObject({
  reference: comparisonReference,
  goal: z.enum(["preservation", "recovery"]),
  outcome: verificationOutcome,
  control: experimentArm.nullable(),
  treatment: experimentArm.nullable(),
  recovery: recoveryEvidence.optional(),
  repair_offer: z
    .strictObject({
      target_id: z.uuid(),
      target_label: z.string().min(1),
      declined: z.boolean(),
    })
    .optional(),
  repair_approval: repairApproval.optional(),
});

/** Bounded read-only comparisons authorized under one exact Finding revision. */
export const findingExperiments = z.strictObject({
  experiments: z.array(comparison).max(8),
  truncated: z.boolean(),
});

/** Sealed comparison returned by Core. */
export type ExperimentReport = z.infer<typeof comparison>;

/** Safe facts and independent verdict for one check published in a comparison. */
export type ExperimentCheck = z.infer<typeof experimentCheck>;

/** Exact text the owner approved for one matched task and its answers. */
export type ComparedAnswers = z.infer<typeof comparedAnswers>;
/** Owner-released observations of what actually entered each affected request. */
export type AnswerTrace = z.infer<typeof answerTrace>;

/** Status of local permission to repair one specific target. */
export type RepairApproval = z.infer<typeof repairApproval>;
