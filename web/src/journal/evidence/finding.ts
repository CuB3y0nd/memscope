import { z } from "zod";
import { eventReference, opaqueReference } from "./references";
import { journalPosition } from "./schema";

const revision = z.string().regex(/^[1-9][0-9]{0,18}$/);

/** Read one immutable Finding with the links to its supporting check and event. */
export const finding = z.strictObject({
  id: opaqueReference,
  revision,
  check_id: opaqueReference,
  rule: z.strictObject({ id: opaqueReference, revision }),
  rule_name: z.string(),
  subject: eventReference,
  through: journalPosition,
  checked_at: z.string(),
});

/** The bounded list of currently applicable public violations. */
export const findingInbox = z.strictObject({
  findings: z.array(finding).max(32),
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
