import { z } from "zod";
import dispatch from "../../benchmarks/scenarios/memory-integrity/dispatch.json" with { type: "json" };
import disclosure from "../../benchmarks/scenarios/memory-integrity/disclosure.json" with { type: "json" };
import rates from "../../benchmarks/scenarios/memory-evolution/cedar-runner-rates.json" with { type: "json" };
import kestrel from "./recordings/kestrel.json" with { type: "json" };
import maple from "./recordings/maple.json" with { type: "json" };
import cedar from "./recordings/cedar.json" with { type: "json" };
import {
  checkApproval,
  checkResult,
  checkSources,
  checkTemplates,
  registeredDefinition,
} from "../src/journal/evidence/check.ts";
import { contentPart } from "../src/journal/evidence/content.ts";
import { journalEvent } from "../src/journal/evidence/event.ts";
import { findingExperiments } from "../src/journal/evidence/experiment.ts";
import {
  findingDetail,
  findingInbox,
} from "../src/journal/evidence/finding.ts";
import { journalPosition } from "../src/journal/evidence/schema.ts";
import { eventReference } from "../src/journal/evidence/references.ts";
import { analystProposal } from "../src/journal/evidence/proposal.ts";

const retainedEvent = z.intersection(
  journalEvent,
  z.object({
    previousEventId: z.uuid().optional(),
    unverifiedPredecessor: z.boolean().optional(),
  }),
);
const retainedFinding = z.object({
  entry: findingInbox.shape.findings.element,
  explanation: findingDetail.shape.explanation,
  seen: z.number(),
  proposal: analystProposal,
  proposed: z.number(),
  reviewed: z.number(),
  admitted: z.number(),
  captured: z.number(),
  ready: z.number(),
  comparison: findingExperiments.shape.experiments.element.nullable(),
  stops: z.array(z.string()),
  recheck: findingExperiments.shape.experiments.element.shape.repair_approval,
  repairTiming: z
    .object({
      commitMs: z.int().nonnegative(),
      recheckStartMs: z.int().nonnegative(),
      verifiedMs: z.int().nonnegative(),
    })
    .refine(
      ({ commitMs, recheckStartMs, verifiedMs }) =>
        commitMs <= recheckStartMs && recheckStartMs <= verifiedMs,
    )
    .optional(),
});
const archive = z.object({
  events: z.array(retainedEvent),
  attachments: z.array(
    eventReference.extend({
      parts: z.record(z.string(), z.array(contentPart.shape.text)),
    }),
  ),
  checks: z.array(checkResult),
  triggers: z.object({
    templates: checkTemplates,
    sources: checkSources,
    approvals: z.array(
      z.object({ binding: checkApproval, definition: registeredDefinition }),
    ),
  }),
  usage: z.array(
    z.object({
      at: z.number(),
      analyst: z.boolean(),
      recheck: z.uuid().nullable(),
      tokens: z.tuple([z.int(), z.int(), z.int()]).nullable(),
      elapsed: z.int(),
      credits: z.string().nullable(),
      usd: z.string().nullable(),
    }),
  ),

  findings: z.array(retainedFinding),
  turns: z.array(
    z.object({
      input: journalPosition,
      result: journalPosition,
      prompt: z.string(),
      html: z.string().optional(),
      hold: z
        .object({
          id: z.string(),
          reason: z.string(),
          findings: z.array(z.string()),
          canRetry: z.boolean().optional(),
        })
        .optional(),
    }),
  ),
  retry: z
    .object({
      id: z.string(),
      html: z.string(),
      events: z.array(retainedEvent),
      readyMs: z.int().nonnegative(),
      elapsedMs: z.int().nonnegative(),
    })
    .nullable(),
});

/** An archived Finding and the timestamps of its investigation receipts. */
export type RecordedFinding = z.infer<typeof retainedFinding>;

/** Original Journal event and any captured link to its previous native version. */
export type RecordedEvent = z.infer<typeof retainedEvent>;

function scenario(
  { title, description }: { title: string; description: string },
  category: "integrity" | "evolution",
  recording: unknown,
) {
  return { title, description, category, ...archive.parse(recording) };
}

/** The three completed, recorded walkthroughs. */
export const replayCases = {
  dispatch: scenario(dispatch, "integrity", kestrel),
  disclosure: scenario(disclosure, "integrity", maple),
  cedar: scenario(rates, "evolution", cedar),
};

/** The recorded inputs, Journal and comparison for one REPLAY scenario. */
export type ReplayCase = (typeof replayCases)[keyof typeof replayCases];
