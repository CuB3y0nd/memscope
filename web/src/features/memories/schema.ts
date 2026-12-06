import { z } from "zod";

/** Wire schema for an immutable Journal version. */
export const version = z.object({
  source_id: z.string(),
  version_id: z.string(),
  native_id: z.string(),
  text: z.string(),
  captured_by: z.string(),
});
/** A validated memory version and its capture reference. */
export type Version = z.infer<typeof version>;
