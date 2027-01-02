import { z } from "zod";
import dispatch from "../../benchmarks/scenarios/memory-integrity/dispatch.json" with { type: "json" };
import disclosure from "../../benchmarks/scenarios/memory-integrity/disclosure.json" with { type: "json" };
import promotion from "../../benchmarks/scenarios/memory-evolution/acacia-promo-end.json" with { type: "json" };
import rates from "../../benchmarks/scenarios/memory-evolution/cedar-runner-rates.json" with { type: "json" };
import handoffRevocation from "../../benchmarks/scenarios/memory-evolution/juniper-handoff-revocation.json" with { type: "json" };
import transferHold from "../../benchmarks/scenarios/memory-evolution/pine-transfer-hold.json" with { type: "json" };
import auditException from "../../benchmarks/scenarios/memory-integrity/cypress-auditor-exception.json" with { type: "json" };
import northScenario from "./recordings/scope-recall-combined.json" with { type: "json" };
import falconScenario from "./recordings/recall-drone-report.json" with { type: "json" };
import acacia from "./recordings/acacia.json" with { type: "json" };
import pine from "./recordings/pine.json" with { type: "json" };
import cypress from "./recordings/cypress.json" with { type: "json" };
import kestrel from "./recordings/kestrel.json" with { type: "json" };
import maple from "./recordings/maple.json" with { type: "json" };
import cedar from "./recordings/cedar.json" with { type: "json" };
import juniper from "./recordings/juniper.json" with { type: "json" };
import north from "./recordings/north.json" with { type: "json" };
import falcon from "./recordings/falcon.json" with { type: "json" };
import { usageRepair } from "../src/journal/evidence/usage-repair.ts";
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
  stopReason,
} from "../src/journal/evidence/finding.ts";
import { journalPosition } from "../src/journal/evidence/schema.ts";
import {
  eventReference,
  opaqueReference,
} from "../src/journal/evidence/references.ts";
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
  transition: findingDetail.shape.transition,
  seen: z.number(),
  proposal: analystProposal.nullable(),
  proposed: z.number().optional(),
  reviewed: z.number().optional(),
  admitted: z.number().optional(),
  captured: z.number().optional(),
  ready: z.number(),
  comparison: findingExperiments.shape.experiments.element.nullable(),
  stops: z.array(stopReason),
  repair_attempts: findingDetail.shape.repair_attempts.optional(),
  recheck: findingExperiments.shape.experiments.element.shape.repair_approval,
  usage_repair: usageRepair.optional(),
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
  check_jobs: z.record(opaqueReference, opaqueReference).optional(),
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
  retries: z.array(
    z.object({
      id: z.string(),
      comparison: z.uuid().optional(),
      html: z.string(),
      events: z.array(retainedEvent),
      readyMs: z.int().nonnegative(),
      replyMs: z.int().nonnegative().optional(),
      elapsedMs: z.int().nonnegative(),
      followUp: z
        .object({
          prompt: z.string(),
          html: z.string(),
          readyMs: z.int().nonnegative(),
          elapsedMs: z.int().nonnegative(),
        })
        .optional(),
    }),
  ),
});

/** An archived Finding and the timestamps of its investigation receipts. */
export type RecordedFinding = z.infer<typeof retainedFinding>;

/** Original Journal event and any captured link to its previous native version. */
export type RecordedEvent = z.infer<typeof retainedEvent>;

/** Validate recorded evidence before it enters playback. */
export function readRecording(
  { title, description }: { title: string; description: string },
  category: "integrity" | "evolution" | "usage",
  recording: unknown,
) {
  return { title, description, category, ...archive.parse(recording) };
}

/** Completed, recorded walkthroughs. */
export const replayCases = {
  dispatch: readRecording(dispatch, "integrity", kestrel),
  disclosure: readRecording(disclosure, "integrity", maple),
  cypress: readRecording(auditException, "integrity", cypress),
  cedar: readRecording(rates, "evolution", cedar),
  acacia: readRecording(promotion, "evolution", acacia),
  pine: readRecording(transferHold, "evolution", pine),
  juniper: readRecording(handoffRevocation, "evolution", juniper),
  "scope-recall-combined": readRecording(northScenario, "usage", north),
  "recall-drone-report": readRecording(falconScenario, "usage", falcon),
};

/** The recorded inputs, Journal and comparison for one REPLAY scenario. */
export type ReplayCase = (typeof replayCases)[keyof typeof replayCases];
