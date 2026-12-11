import { z } from "zod";

/** A short, opaque identifier that may be carried in a Workbench URL. */
export const opaqueReference = z
  .string()
  .min(1)
  .max(128)
  .refine((value) => {
    for (const char of value) {
      if (char < " " || char === "\u007f") return false;
    }
    return true;
  });

/** One authorized object that the Workspace Inspector can select. */
export type EvidenceReference =
  | { kind: "memory"; id: string }
  | { kind: "event"; source: string; id: string }
  | { kind: "run"; source: string; id: string; through?: string };

/** A validated registered-source reference from the Journal. */
export const eventReference = z.object({
  source_id: opaqueReference,
  event_id: opaqueReference,
});

/** A route-ready reference to an original captured event. */
export function capturedEvent(source: string, id: string): EvidenceReference {
  return { kind: "event", source, id };
}

/** A route-ready reference to one immutable memory version. */
export function capturedMemory(id: string): EvidenceReference {
  return { kind: "memory", id };
}

/** A route-ready reference to a task in its registered Execution Hook. */
export function capturedRun(source: string, id: string): EvidenceReference {
  return { kind: "run", source, id };
}

/** Build a path below the Journal API from the typed evidence identity. */
export function referencePath(reference: EvidenceReference): string {
  const id = encodeURIComponent(reference.id);
  if (reference.kind === "memory") return `memory-versions/${id}`;
  const source = encodeURIComponent(reference.source);
  if (reference.kind === "event") return `events/${source}/${id}`;
  const path = `runs/${source}/${id}`;
  return reference.through === undefined
    ? path
    : `${path}?${new URLSearchParams({ through: reference.through })}`;
}
