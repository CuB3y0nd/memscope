import { z } from "zod";
import type { JournalReader } from "./client";
import { journalPosition } from "./schema";

const partNumber = z.int().min(0).max(0xffff_ffff);

const contentSummary = z
  .object({
    field: z.enum([
      "task_output",
      "model_context",
      "extraction_new_messages",
      "extraction_recent_messages",
      "extraction_existing_memories",
      "extraction_response",
    ]),
    status: z.enum(["available", "partial"]),
    byte_length: journalPosition,
    chunks: partNumber.min(1),
    received: partNumber,
  })
  .refine(
    ({ status, chunks, received }) =>
      received <= chunks && (status === "partial" || received === chunks),
  );

/** Content attached to specific fields of an authorized Journal observation. */
export type ContentSummary = z.infer<typeof contentSummary>;

/** Validate summaries on an observation without opening its content. */
export const contentSummaries = z
  .array(contentSummary)
  .max(6)
  .refine(
    (values) =>
      new Set(values.map(({ field }) => field)).size === values.length,
  );

/** The authorized observation that owns the requested content. */
export type ContentScope = {
  source: string;
  event: string;
  read: JournalReader;
  summaries: ContentSummary[] | undefined;
};

const chunk = z.object({ index: partNumber, text: z.string().max(8192) });

/**
 * Read one original UTF-8 part through its observation and field.
 * The caller cancels the request when the current part is replaced.
 */
export async function readContentPart(
  { event, read, source }: Pick<ContentScope, "event" | "read" | "source">,
  field: ContentSummary["field"],
  index: number,
  signal: AbortSignal,
): Promise<string> {
  const path = `events/${encodeURIComponent(source)}/${encodeURIComponent(event)}/content/${field}/${index.toString(10)}`;
  const part = chunk.parse(await read(path, signal));
  if (part.index !== index)
    throw new Error("The Journal returned the wrong part.");
  return part.text;
}
