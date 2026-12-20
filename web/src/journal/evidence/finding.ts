import { z } from "zod";
import { checkReference } from "./check";
import { eventReference, opaqueReference } from "./references";
import { journalPosition } from "./schema";

const revision = z.string().regex(/^[1-9][0-9]{0,18}$/);

const finding = z.strictObject({
  id: opaqueReference,
  revision,
  check_id: opaqueReference,
  check: checkReference,
  check_name: z.string(),
  subject_kind: z.string(),
  has_comparison: z.boolean(),
  subject: eventReference,
  through: journalPosition,
  checked_at: z.string(),
});

/** Read one immutable Finding and whether its supporting check still applies. */
export const findingDetail = z.strictObject({
  finding,
  current: z.boolean(),
  explanation: z
    .strictObject({
      reason: z.string(),
      write_excerpt: z.string().nullable(),
      source_excerpt: z
        .strictObject({ slot: z.int().nonnegative(), text: z.string() })
        .nullable(),
    })
    .nullable(),
});

/** A Finding and whether its check still applies in the current view. */
export type FindingDetail = z.infer<typeof findingDetail>;

const findingExcerpt = z.strictObject({
  before: z.string(),
  highlight: z.string().min(1),
  after: z.string(),
  earlier: z.boolean(),
  later: z.boolean(),
});

const conversationHighlight = z.strictObject({
  sha256: z.string().regex(/^[a-f0-9]{64}$/),
  byte_length: z.int().positive().max(262144),
  start: z.int().nonnegative().max(262144),
  text: z.string().min(1).max(512),
});

/** Exact reviewer selection tied to the byte-for-byte captured conversation. */
export type ConversationHighlight = z.infer<typeof conversationHighlight>;

/** Literal context and the exact extraction that owns approved highlights. */
export const findingEvidence = z
  .strictObject({
    extraction: eventReference,
    source: findingExcerpt.nullable(),
    memory: findingExcerpt.nullable(),
    conversation: conversationHighlight.nullable(),
  })
  .nullable();

/** A recorded excerpt with its verified highlight and actual clipping. */
export type FindingExcerpt = z.infer<typeof findingExcerpt>;

/** Read one verified model request linked to the reviewed memory version. */
export const findingMemoryUse = z
  .strictObject({ context: eventReference, through: journalPosition })
  .nullable();

/** The bounded list of currently applicable public violations. */
export const findingInbox = z.strictObject({
  findings: z.array(finding.extend({ summary: z.string().nullable() })).max(32),
  truncated: z.boolean(),
});

/** Current inbox row, including the approved public summary. */
export type FindingEntry = z.infer<typeof findingInbox>["findings"][number];

/** A deep link carries only the opaque Finding identity and its exact revision. */
export const findingSelection = z
  .string()
  .regex(/^[a-zA-Z0-9-]{1,128}\/[1-9][0-9]{0,18}$/);

/** Keep the revision paired with its ID when selecting or reopening a Finding. */
export function findingPath({ id, revision }: z.infer<typeof finding>) {
  return `${encodeURIComponent(id)}/${revision}`;
}
