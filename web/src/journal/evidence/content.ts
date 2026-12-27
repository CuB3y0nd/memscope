import { z } from "zod";
import { readJournal } from "../client.ts";
import { journalPosition } from "./schema.ts";

const partNumber = z.int().min(0).max(0xffff_ffff);

const contentSummary = z
  .object({
    field: z.enum([
      "task_output",
      "tool_output",
      "model_request",
      "model_response",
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

/** A bounded part of a field, authorized through the owning event. */
export const contentPart = z.object({
  index: partNumber,
  text: z.string().max(8192),
});

/** Retrieve a particular captured part and reject any mismatched part receipt. */
export async function readContentPart(
  source: string,
  event: string,
  field: ContentSummary["field"],
  index: number,
  signal: AbortSignal,
): Promise<string> {
  const path = `events/${encodeURIComponent(source)}/${encodeURIComponent(event)}/content/${field}/${index.toString(10)}`;
  const part = await readJournal(path, contentPart, signal);
  if (part.index !== index)
    throw new Error("The Journal returned the wrong part.");
  return part.text;
}
