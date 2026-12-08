import { z } from "zod";
import {
  capturedText,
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
  result: taskResult.extend({ event_id: z.string() }).nullable(),
});

/** A validated run with optional entry, context, and result evidence. */
export type RunEvidence = z.infer<typeof runEvidence>;
