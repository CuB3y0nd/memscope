import { z } from "zod";
import { nativeRecordTimes } from "../../journal/schema";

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
