import { z } from "zod";
import { nativeRecordTimes } from "../../journal/schema";

/** Wire schema for an immutable Journal version. */
export const version = z.object({
  source_id: z.string(),
  version_id: z.string(),
  native_id: z.string(),
  text: z.string(),
  captured_by: z.string(),
  native_times: nativeRecordTimes.optional(),
  previous_version_id: z.uuid().optional(),
});
/** A validated memory version and its capture reference. */
export type Version = z.infer<typeof version>;
