import { z } from "zod";
import { checkResult, registeredDefinition, checkReference } from "./check";
import { opaqueReference } from "./references";
import { journalPosition, taskResult } from "./schema";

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

const recoveryEvidence = z.strictObject({
  original_memory: reviewedText,
  replacement_memory: reviewedText,
  affected: comparedAnswers,
  normal: comparedAnswers,
});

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
      })
      .optional(),
  })
  .refine(({ state, recheck }) => {
    if (!recheck) return state !== "verified" && state !== "failed";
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
  "control_not_reproduced",
  "not_met",
  "inconclusive",
]);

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

/** Status of local permission to repair one specific target. */
export type RepairApproval = z.infer<typeof repairApproval>;
