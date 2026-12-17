import { z } from "zod";
import { ruleReference } from "./check";
import { eventReference, opaqueReference } from "./references";
import { journalPosition } from "./schema";

const revision = z.string().regex(/^[1-9][0-9]{0,18}$/);

const finding = z.strictObject({
  id: opaqueReference,
  revision,
  check_id: opaqueReference,
  rule: ruleReference,
  rule_name: z.string(),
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

/** Read one verified model request linked to the reviewed memory version. */
export const findingMemoryUse = z
  .strictObject({ context: eventReference, through: journalPosition })
  .nullable();

/** The bounded list of currently applicable public violations. */
export const findingInbox = z.strictObject({
  findings: z.array(finding.extend({ summary: z.string().nullable() })).max(32),
  truncated: z.boolean(),
});

/** A deep link carries only the opaque Finding identity and its exact revision. */
export const findingSelection = z
  .string()
  .regex(/^[a-zA-Z0-9-]{1,128}\/[1-9][0-9]{0,18}$/);

/** Keep the revision paired with its ID when selecting or reopening a Finding. */
export function findingPath({ id, revision }: z.infer<typeof finding>) {
  return `${encodeURIComponent(id)}/${revision}`;
}
