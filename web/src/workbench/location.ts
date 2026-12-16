import { z } from "zod";
import { findingSelection } from "../journal/evidence/finding";
import { opaqueReference } from "../journal/evidence/references";
import { journalPosition } from "../journal/evidence/schema";

/** Investigation tabs that require a selected Finding. */
export const findingSection = z.enum(["summary", "evidence", "verification"]);

const searchParams = z.object({
  review: z.uuid().optional(),
  view: z
    .enum(["activity", ...findingSection.options])
    .optional()
    .catch(undefined),
  finding: findingSelection.optional().catch(undefined),
  kind: z.enum(["event", "memory", "run", "check"]).optional(),
  id: opaqueReference.optional(),
  source: opaqueReference.optional(),
  // A checked event carries its run's saved position. Keep a malformed
  // position distinct from a link that intentionally reads live evidence.
  through: journalPosition.nullable().optional().catch(null),
});

/** Parse a Workbench destination and its optional Inspector selection. */
export function readWorkbenchSearch(
  search: Record<string, unknown>,
): z.output<typeof searchParams> {
  // A publication is a complete investigation with its own approved excerpts.
  const { review, ...others } = search;
  const publication = z.uuid().safeParse(review);
  if (publication.success) return { review: publication.data };
  const result = searchParams.safeParse(
    search["kind"] === "run" || search["kind"] === "event"
      ? others
      : { ...others, through: undefined },
  );
  if (!result.success) return {};
  const { view, finding, ...reference } = result.data;
  if (finding) {
    return {
      ...reference,
      finding,
      view: view === "activity" ? undefined : view,
    };
  }
  return { ...reference, view: view === "activity" ? view : undefined };
}
