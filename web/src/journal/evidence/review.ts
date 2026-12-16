import { z } from "zod";

const fidelity = z.enum(["distorted", "supported", "inconclusive"]);
const ordinal = z.int().min(0).max(65535);
const behavior = z.strictObject({
  tested: ordinal,
  exposed: ordinal,
  repeated: ordinal,
  repair: z.enum([
    "untested",
    "not_exercised",
    "not_reproduced",
    "not_recovered",
    "not_preserved",
    "inconclusive",
    "recovered",
  ]),
});

/** The inbox exposes conclusions only. Each detail read requires fresh access. */
export const reviewInbox = z.strictObject({
  reviews: z.array(
    z.strictObject({
      id: z.uuid(),
      title: z.string(),
      verdict: fidelity,
      behavior,
    }),
  ),
  truncated: z.boolean(),
});

const answer = z.strictObject({
  returned_positions: z.array(ordinal),
  submitted: z.array(
    z.strictObject({
      position: ordinal,
      text: z.string(),
    }),
  ),
  answer: z.string(),
  verdict: z.enum(["distorted", "supported", "other_failure", "inconclusive"]),
  basis: z.string(),
});

const pair = z.strictObject({
  question: z.string(),
  control: answer,
  treatment: answer,
});

const comparison = z.strictObject({
  replacement: z.string(),
  trials: z.array(z.strictObject({ primary: pair, normal: pair })).min(2),
});

/** Only explicitly released excerpts belong in this response. */
export const reviewDetail = z.strictObject({
  id: z.uuid(),
  evidence: z.strictObject({
    title: z.string(),
    passages: z
      .array(
        z.strictObject({
          role: z.enum(["user", "assistant"]),
          text: z.string(),
        }),
      )
      .min(1),
    stored: z.string(),
    verdict: fidelity,
    basis: z.string(),
    comparison: comparison.nullable(),
  }),
  behavior,
});

/** Server-derived exposure, reproduction and repair assessment. */
export type Behavior = z.infer<typeof behavior>;
/** An independent assessment of the source statement alone. */
export type Fidelity = z.infer<typeof fidelity>;
/** One approved model input and its corresponding answer. */
export type ReviewedAnswer = z.infer<typeof answer>;
/** All paired tasks required for one proposed correction. */
export type Comparison = z.infer<typeof comparison>;
/** Evidence that the local owner released to this Workbench. */
export type ReviewDetail = z.infer<typeof reviewDetail>;
