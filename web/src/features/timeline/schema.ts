import { z } from "zod";
import {
  journalPosition,
  nativeRecordTimes,
  taskOutput,
} from "../../journal/schema";
import type { JournalPage } from "../../journal/use-pages";

const payload = z.discriminatedUnion("kind", [
  z.object({
    kind: z.literal("mutation"),
    native_id: z.string(),
    text: z.string(),
    native_times: nativeRecordTimes.optional(),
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
    kind: z.literal("context_use"),
    run_id: z.string(),
    fragment: z.string().nullable(),
  }),
  z.object({
    kind: z.literal("task_result"),
    run_id: z.string(),
    model: z.string(),
    output: taskOutput,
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
      payload,
    }),
    observed_version_id: z.string().optional(),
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
