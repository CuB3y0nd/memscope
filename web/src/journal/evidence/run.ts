import { z } from "zod";
import { contentSummaries } from "./content";
import { runCoverage } from "./coverage";
import {
  businessTime,
  capturedText,
  mappingCoverage,
  taskAuthentication,
  taskResult,
} from "./schema";

const context = z.object({
  event_id: z.string(),
  invocation_id: z.uuid(),
  model: z.string().nullable(),
  request: capturedText,
  response: capturedText,
  contents: contentSummaries.optional(),
  mapping_coverage: mappingCoverage,
  memories: z
    .array(
      z.object({
        injected: capturedText,
        sources: z
          .array(
            z
              .object({
                source_id: z.string(),
                event_id: z.string(),
                position: z.int().min(0).max(19),
                version_id: z.string().nullable(),
              })
              .nullable(),
          )
          .max(20),
      }),
    )
    .max(20),
});

/** The bounded set of actual observations attached to one run. */
export const runEvidence = z.object({
  source_id: z.string(),
  run_id: z.string(),
  session_id: z.string().nullable(),
  coverage: runCoverage,
  start: z
    .object({
      event_id: z.string(),
      input: capturedText,
      authentication: taskAuthentication.optional(),
      business_time: businessTime.optional(),
    })
    .nullable(),
  contexts: z.array(context).max(8),
  contexts_truncated: z.boolean(),
  tools: z
    .array(
      z.object({
        event_id: z.string(),
        tool_name: z.string(),
        status: z.enum(["returned", "failed", "cancelled"]),
        arguments: capturedText,
        output: capturedText,
        contents: contentSummaries.optional(),
      }),
    )
    .max(8),
  tools_truncated: z.boolean(),
  result: taskResult
    .extend({ event_id: z.string(), contents: contentSummaries.optional() })
    .nullable(),
  recalls: z.object({
    searches: z
      .array(
        z.object({
          source_id: z.string(),
          event_id: z.string(),
          query: z.string(),
          hits: z
            .array(
              z.object({
                native_id: z.string(),
                text: z.string(),
                version_id: z.string().nullable(),
              }),
            )
            .max(20),
        }),
      )
      .max(5),
    truncated: z.boolean(),
  }),
});

/** A validated run with distinct calls and optional entry and outcome. */
export type RunEvidence = z.infer<typeof runEvidence>;
