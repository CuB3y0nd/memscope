import { z } from "zod";
import { contentSummaries } from "../../journal/content";
import {
  capturedText,
  journalPosition,
  nativeRecordTimes,
  taskAuthentication,
  taskResult,
} from "../../journal/schema";
import type { JournalPage } from "../../journal/use-pages";

const operation = z.object({
  kind: z.literal("operation"),
  name: z.literal("extract"),
  status: z.enum(["returned", "failed", "cancelled"]),
  inputs: z.object({
    new_messages: capturedText,
    recent_messages: capturedText,
    existing_memories: capturedText,
  }),
  output: capturedText,
});

const versionPreview = z.object({ version_id: z.string(), text: z.string() });

const operationWrites = z.object({
  writes: z.array(versionPreview),
  truncated: z.boolean(),
});

/** Evidence displayed for one extracted set of memory candidates. */
export type Operation = z.infer<typeof operation>;

/** Immutable version links for confirmed writes associated with the operation. */
export type OperationWrites = z.infer<typeof operationWrites>;

const payload = z.discriminatedUnion("kind", [
  operation,
  z
    .object({
      kind: z.literal("mutation"),
      native_id: z.string(),
      change: z.enum(["write", "delete"]).default("write"),
      text: z.string().optional(),
      native_times: nativeRecordTimes.optional(),
    })
    .refine(({ change, text, native_times }) =>
      change === "write"
        ? text !== undefined
        : text === undefined && native_times === undefined,
    ),
  z.object({
    kind: z.literal("state_observed"),
    native_id: z.string(),
    text: z.string(),
    snapshot: z.object({
      native_scope: z.string(),
      scope_lifecycle: z.uuid(),
      captured_at: z.string(),
    }),
  }),
  z.object({
    kind: z.literal("retrieval"),
    query: z.string(),
    hits: z.array(
      z.object({
        native_id: z.string(),
        text: z.string(),
      }),
    ),
  }),
  z.object({
    kind: z.literal("capture_gap"),
    dropped: z.int().positive().max(4_294_967_295),
  }),
  z.object({
    kind: z.literal("task_started"),
    run_id: z.string(),
    input: capturedText,
  }),
  z.object({
    kind: z.literal("context_use"),
    run_id: z.string(),
    fragment: z.string().nullable(),
  }),
  taskResult.extend({
    kind: z.literal("task_result"),
    run_id: z.string(),
  }),
]);
const event = z
  .object({
    source_id: z.string(),
    position: journalPosition,
    received_at: z.string(),
    observation: z.object({
      event_id: z.string(),
      session_id: z.string().nullable(),
      operation_id: z.string().optional(),
      authentication: taskAuthentication.optional(),
      payload,
    }),
    observed_version_id: z.string().optional(),
    contents: contentSummaries.optional(),
    operation_event_id: z.string().optional(),
    operation_writes: operationWrites.optional(),
    deletion_history: z
      .object({ versions: z.array(versionPreview), truncated: z.boolean() })
      .optional(),
    recall_versions: z.array(z.string().nullable()),
  })
  .refine(({ observation, recall_versions }) =>
    observation.payload.kind === "retrieval"
      ? recall_versions.length === observation.payload.hits.length
      : recall_versions.length === 0,
  );

/** One validated event and the version links for its recall slots. */
export type Event = z.infer<typeof event>;

const eventPage = z.object({
  events: z.array(event),
  through: journalPosition,
  next_cursor: z.string().nullable(),
});

/** Read the page format returned by the Timeline query. */
export function parseEventPage(value: unknown): JournalPage<Event> {
  const page = eventPage.parse(value);
  return {
    items: page.events,
    through: page.through,
    nextCursor: page.next_cursor,
  };
}

/** Read the exact event format used by historical links. */
export function parseEvent(value: unknown): Event {
  return event.parse(value);
}

/** Journal endpoint for a Timeline that includes run evidence. */
export const timelinePath = "events/page?include_runs=true";
