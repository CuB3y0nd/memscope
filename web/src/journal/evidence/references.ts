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

/** One authorized object that the Workbench Inspector can select. */
export type EvidenceReference =
  | { kind: "memory"; id: string }
  | { kind: "check"; id: string }
  | { kind: "event"; source: string; id: string; through?: string | null }
  | { kind: "run"; source: string; id: string; through?: string | null };

/** A validated registered-source reference from the Journal. */
export const eventReference = z.object({
  source_id: opaqueReference,
  event_id: opaqueReference,
});

/** An exact event reference. A saved position applies to the related run link. */
export function capturedEvent(
  source: string,
  id: string,
  through?: string | null,
): EvidenceReference {
  return {
    kind: "event",
    source,
    id,
    ...(through === undefined ? {} : { through }),
  };
}

/** A route-ready reference to one immutable memory version. */
export function capturedMemory(id: string): EvidenceReference {
  return { kind: "memory", id };
}

/** A route-ready reference to a task in its registered Execution Hook. */
export function capturedRun(
  source: string,
  id: string,
  through?: string | null,
): EvidenceReference {
  return {
    kind: "run",
    source,
    id,
    ...(through === undefined ? {} : { through }),
  };
}

/** Build the Journal API path, or omit the request for an invalid run position. */
export function referencePath(
  reference: EvidenceReference,
): string | undefined {
  const id = encodeURIComponent(reference.id);
  if (reference.kind === "memory") return `memory-versions/${id}`;
  if (reference.kind === "check") return `checks/${id}`;
  const source = encodeURIComponent(reference.source);
  if (reference.kind === "event") return `events/${source}/${id}`;
  if (reference.through === null) return undefined;
  const path = `runs/${source}/${id}`;
  return reference.through === undefined
    ? path
    : `${path}?${new URLSearchParams({ through: reference.through })}`;
}
