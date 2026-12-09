import { z } from "zod";
import { contentSummaries } from "../../journal/content";
import {
  capturedText,
  nativeRecordTimes,
  taskAuthentication,
  taskResult,
} from "../../journal/schema";

/** Wire schema for one run and its captured evidence. */
export const runEvidence = z.object({
  source_id: z.string(),
  run_id: z.string(),
  session_id: z.string(),
  start: z
    .object({
      event_id: z.string(),
      input: capturedText,
      authentication: taskAuthentication.optional(),
    })
    .nullable(),
  context: z
    .object({
      event_id: z.string(),
      fragment: z.string().nullable(),
      contents: contentSummaries.optional(),
      retrieval: z
        .object({
          source_id: z.string(),
          event_id: z.string(),
          position: z.int().min(0).max(19),
          version_id: z.string().nullable(),
        })
        .nullable(),
    })
    .nullable(),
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

/** A validated run with optional entry, context, and result evidence. */
export type RunEvidence = z.infer<typeof runEvidence>;

const traceEvent = z.object({
  source_id: z.string(),
  event_id: z.string(),
  received_at: z.string(),
});

/** Validate the original observations that support a submitted memory trace. */
export const memorySourceTrace = z.object({
  context: traceEvent,
  recall: z
    .object({ event: traceEvent, position: z.int().min(0).max(19) })
    .nullable(),
  version: z
    .object({
      version_id: z.string(),
      text: z.string(),
      native_times: nativeRecordTimes.optional(),
    })
    .nullable(),
  write: traceEvent.nullable(),
  extraction: traceEvent.nullable(),
  stop: z
    .enum(["recall_unverified", "version_unverified", "extraction_unavailable"])
    .nullable(),
});

/** One bounded path back through recorded evidence for a model request. */
export type MemorySourceTrace = z.infer<typeof memorySourceTrace>;
