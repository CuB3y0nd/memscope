import { z } from "zod";
import { eventReference } from "./references";
import { journalPosition, nativeRecordTimes, receivedAt } from "./schema";

/** Wire schema for an immutable Journal version. */
export const version = z.object({
  source_id: z.string(),
  version_id: z.string(),
  native_id: z.string(),
  text: z.string().nullable(),
  captured_by: z.string(),
  native_times: nativeRecordTimes.optional(),
  previous_version_id: z.uuid().optional(),
});
/** A validated memory version and its capture reference. */
export type Version = z.infer<typeof version>;

const lineageCapture = z.object({
  version_id: z.string(),
  captured_by: eventReference,
  session_id: z.string().nullable(),
  received_at: receivedAt,
  previous_version_id: z.string().nullable(),
  unverified_predecessor: z.boolean(),
});

/** Light, bounded native version history in both directions from an anchor. */
export const versionLineage = z.object({
  through: journalPosition,
  versions: z.array(lineageCapture),
  limited: z.boolean(),
});

/** One capture and its direct verified edge. */
export type LineageCapture = z.infer<typeof lineageCapture>;

const memorySearchHit = version
  .pick({
    source_id: true,
    version_id: true,
    captured_by: true,
  })
  .extend({ text: z.string() });

/** One matched version and its original evidence references. */
export type MemorySearchHit = z.infer<typeof memorySearchHit>;

/** Bounded literal-text search results from the Journal. */
export const memorySearchResults = z.object({
  versions: z.array(memorySearchHit).max(100),
  truncated: z.boolean(),
});

/** Validated observed versions and their truncation state. */
export type MemorySearchResults = z.infer<typeof memorySearchResults>;

const snapshot = z.object({ event: eventReference, captured_at: z.string() });

/** The currently known state of the native record behind an exact version. */
export const memoryHead = z.discriminatedUnion("status", [
  z.object({ status: z.literal("known_at_snapshot"), snapshot }),
  z.object({
    status: z.literal("unknown"),
    reason: z.enum([
      "no_verified_baseline",
      "unordered_writes",
      "unverified_after_snapshot",
    ]),
    deletion: eventReference.optional(),
    snapshot: snapshot.optional(),
  }),
]);

const use = z.object({
  source_id: z.string(),
  run_id: z.string(),
  session_id: z.string().nullable(),
  context_event_id: z.string(),
  position: journalPosition,
  received_at: receivedAt,
});

/** One stable, bounded page of confirmed uses of an exact version. */
export const memoryUses = z.object({
  uses: z.array(use),
  through: journalPosition,
  next_cursor: z.string().nullable(),
});
