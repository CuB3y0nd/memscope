import { z } from "zod";
import { contentSummaries } from "./content.ts";
import { eventReference } from "./references.ts";
import {
  businessTime,
  capturedText,
  journalPosition,
  nativeRecordTimes,
  mappingCoverage,
  producerSequence,
  receivedAt,
  taskAuthentication,
  taskResult,
} from "./schema.ts";

const operation = z.object({
  kind: z.literal("operation"),
  name: z.literal("extract"),
  status: z.enum(["returned", "failed", "cancelled"]),
  inputs: z.object({
    new_messages: capturedText,
    recent_messages: capturedText,
    existing_memories: capturedText,
    request: capturedText.optional(),
    recent_message_sources: z
      .array(
        eventReference.extend({
          start: z.int().nonnegative().max(262144),
          input_at: z.string().max(256),
        }),
      )
      .max(10)
      .optional(),
  }),
  output: capturedText,
});

const memoryFailure = z.object({
  kind: z.literal("operation"),
  name: z.literal("memory"),
  status: z.enum(["failed", "cancelled"]),
  inputs: z.object({ action: z.enum(["add", "update", "delete"]) }),
  output: z.object({ status: z.literal("not_captured") }),
});

const toolOperation = z.object({
  kind: z.literal("operation"),
  name: z.literal("tool"),
  status: z.enum(["returned", "failed", "cancelled"]),
  inputs: z.object({ tool_name: z.string(), arguments: capturedText }),
  output: capturedText,
});

const versionPreview = z.object({
  version_id: z.string(),
  text: z.string().nullable(),
});

const operationWrites = z.object({
  writes: z.array(versionPreview),
  truncated: z.boolean(),
});

/** Evidence displayed for one extracted set of memory candidates. */
export type Operation = z.infer<typeof operation>;

/** Immutable version links for confirmed writes associated with the operation. */
export type OperationWrites = z.infer<typeof operationWrites>;

const payload = z.union([
  z.discriminatedUnion("name", [operation, toolOperation, memoryFailure]),
  z.discriminatedUnion("kind", [
    z
      .object({
        kind: z.literal("mutation"),
        native_id: z.string(),
        change: z.enum(["write", "delete"]),
        text: z.string().nullable(),
        native_times: nativeRecordTimes.optional(),
        native_write: z.object({ position: z.string() }).optional(),
        extraction_event_id: z.uuid().optional(),
      })
      .refine(
        ({ change, text, native_times, extraction_event_id }) =>
          change === "write" ||
          (text === null &&
            native_times === undefined &&
            extraction_event_id === undefined),
      ),
    z.object({
      kind: z.literal("state_observed"),
      native_id: z.string().nullable(),
      text: z.string().nullable(),
      members: z.array(z.uuid()).optional(),
      snapshot: z.object({
        native_scope: z.string(),
        scope_lifecycle: z.uuid(),
        captured_at: z.string(),
        through_event: z
          .object({ source_id: z.string(), event_id: z.uuid() })
          .nullable(),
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
      kind: z.literal("task_started"),
      input: capturedText,
    }),
    z.object({
      kind: z.literal("context_use"),
      invocation_id: z.uuid(),
      model: z.string().optional(),
      request: capturedText,
      response: capturedText,
      memories: z
        .array(
          z.object({
            injected: capturedText,
            sources: z
              .array(
                z.object({
                  source_id: z.string(),
                  event_id: z.uuid(),
                  position: z.int().min(0).max(19),
                  native_id: z.string(),
                }),
              )
              .max(20),
          }),
        )
        .max(20),
      mapping_coverage: mappingCoverage,
    }),
    taskResult.extend({
      kind: z.literal("task_result"),
    }),
  ]),
]);
/** Exact shape of a stored Journal observation. */
export const journalEvent = z
  .object({
    source_id: z.string(),
    position: journalPosition,
    received_at: receivedAt,
    observation: z
      .object({
        event_id: z.string(),
        producer_id: z.uuidv4().optional(),
        producer_epoch: z.uuidv4().optional(),
        sequence: producerSequence.optional(),
        session_id: z.string().nullable(),
        operation_id: z.string().optional(),
        run_id: z.string().nullish(),
        authentication: taskAuthentication.optional(),
        request_context: z.object({ business_time: businessTime }).optional(),
        payload,
      })
      .refine(({ payload, operation_id, event_id }) =>
        payload.kind === "mutation" ||
        payload.kind === "operation" ||
        payload.kind === "retrieval"
          ? operation_id !== undefined && operation_id !== event_id
          : operation_id === undefined,
      )
      .refine(
        ({ producer_id, producer_epoch, sequence, payload }) =>
          (producer_id !== undefined && producer_epoch !== undefined) ||
          (payload.kind === "state_observed" &&
            producer_id === undefined &&
            producer_epoch === undefined &&
            sequence === undefined),
      ),
    observed_version_id: z.string().optional(),
    contents: contentSummaries.optional(),
    failure_event_id: z.string().optional(),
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
export type Event = z.infer<typeof journalEvent>;

/** Returned page and its fixed knowledge boundary. */
export const eventPage = z.object({
  events: z.array(journalEvent),
  through: journalPosition,
  next_cursor: z.string().nullable(),
});
