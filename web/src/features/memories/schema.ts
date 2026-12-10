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

const memorySearchHit = version.pick({
  source_id: true,
  version_id: true,
  captured_by: true,
  text: true,
});

/** One matched version and its original evidence references. */
export type MemorySearchHit = z.infer<typeof memorySearchHit>;

/** Bounded literal-text search results from the Journal. */
export const memorySearchResults = z.object({
  versions: z.array(memorySearchHit).max(100),
  truncated: z.boolean(),
});

/** Validated observed versions and their truncation state. */
export type MemorySearchResults = z.infer<typeof memorySearchResults>;

const textDiffSegment = z.object({
  status: z.enum(["unchanged", "removed", "added"]),
  text: z.string(),
});

const attributeDiff = z.object({
  before: z.string().nullable(),
  after: z.string().nullable(),
  changed: z.boolean(),
});

/** Wire schema for a deterministic comparison of two exact versions. */
export const versionDiff = z.object({
  before: version,
  after: version,
  text: z.object({
    changed: z.boolean(),
    segments: z.array(textDiffSegment),
  }),
  native_times: z.object({
    created_at: attributeDiff,
    updated_at: attributeDiff,
  }),
});

/** A validated text and native-timestamp comparison. */
export type VersionDiff = z.infer<typeof versionDiff>;
