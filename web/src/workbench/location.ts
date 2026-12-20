import { z } from "zod";
import { findingSelection } from "../journal/evidence/finding";
import { opaqueReference } from "../journal/evidence/references";
import { journalPosition } from "../journal/evidence/schema";

/** Investigation tabs that require a selected Finding. */
export const findingSection = z.enum(["summary", "evidence", "verification"]);

const searchParams = z.object({
  view: z
    .enum(["activity", ...findingSection.options])
    .optional()
    .catch(undefined),
  trace: z.enum(["tasks", "memory"]).optional().catch(undefined),
  finding: findingSelection.optional().catch(undefined),
  observation: opaqueReference.optional().catch(undefined),
  observationSource: opaqueReference.optional().catch(undefined),
  kind: z.enum(["event", "memory", "run", "check"]).optional(),
  id: opaqueReference.optional(),
  source: opaqueReference.optional(),
  // A checked event carries its run's saved position. Keep a malformed
  // position distinct from a link that intentionally reads live evidence.
  through: journalPosition.nullable().optional().catch(null),
});

/** Resolve the active Traces page for both canonical and saved evidence links. */
export function traceView({
  trace,
  view,
  observation,
}: z.output<typeof searchParams>) {
  return trace ?? (view === "activity" || observation ? "memory" : "tasks");
}

/** Parse a Workbench destination, linked observation and optional Inspector. */
export function readWorkbenchSearch(
  search: Record<string, unknown>,
): z.output<typeof searchParams> {
  const result = searchParams.safeParse(
    search["kind"] === "run" || search["kind"] === "event"
      ? search
      : { ...search, through: undefined },
  );
  if (!result.success) return {};
  const { view, finding, trace, observation, observationSource, ...reference } =
    result.data;
  const selection =
    observation && observationSource ? { observation, observationSource } : {};
  if (finding) {
    return {
      ...reference,
      finding,
      view: view === "activity" ? undefined : view,
    };
  }
  return {
    ...reference,
    ...selection,
    trace,
    view: view === "activity" ? view : undefined,
  };
}
