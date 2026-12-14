import { z } from "zod";
import { checkResult, ruleReference } from "./check";
import { opaqueReference } from "./references";
import { journalPosition } from "./schema";

const outcome = checkResult.shape.outcome;

const experimentCheck = z.strictObject({
  check_id: opaqueReference,
  rule: ruleReference,
  rule_name: z.string(),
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

const comparison = z.strictObject({
  reference: z.strictObject({
    id: z.uuid(),
    revision: z.string().regex(/^[1-9][0-9]{0,18}$/),
  }),
  goal: z.enum(["preservation", "recovery"]),
  outcome: z.enum([
    "passed",
    "control_not_reproduced",
    "not_met",
    "inconclusive",
  ]),
  control: experimentArm.nullable(),
  treatment: experimentArm.nullable(),
});

/** Bounded read-only comparisons authorized under one exact Finding revision. */
export const findingExperiments = z.strictObject({
  experiments: z.array(comparison).max(8),
  truncated: z.boolean(),
});

/** Sealed comparison returned by Core. */
export type ExperimentReport = z.infer<typeof comparison>;
