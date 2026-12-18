import { z } from "zod";

const availability = z.enum(["available", "unavailable"]);

const backendObservation = z.enum([
  "extract",
  "write",
  "recall",
  "recall_revision",
  "delete",
]);

/** Registered input sources visible under the browser read session. */
export const captureSources = z.object({
  backend_source_id: z.string(),
  execution_source_id: z.string(),
  backend_connection_confirmed: z.boolean(),
  execution_connection_confirmed: z.boolean(),
  backend_profile: z
    .object({
      adapter: z.string(),
      version: z.string(),
      observations: z
        .array(backendObservation)
        .max(backendObservation.options.length),
    })
    .nullable()
    .optional(),
});

/** Scope available for distinguishing real capture roles in the Workbench. */
export type CaptureSources = z.infer<typeof captureSources>;

/** Resolve a role only when the exact source is the registered source for it. */
export function captureRole(
  source: string,
  registration: CaptureSources | undefined,
): string {
  if (source === registration?.backend_source_id) return "Backend Adapter";
  if (source === registration?.execution_source_id) return "Execution Hook";
  return "Registered source";
}

/** Runtime capability states reported by the server for this deployment. */
export const settings = z.object({
  observations: availability,
  findings: availability,
  checks: availability,
  experiments: availability,
  analyst: availability,
  apply: availability,
  capture_sources: captureSources,
});

/** Availability of each independently configured debugging capability. */
export type Settings = z.infer<typeof settings>;

/** Health result for the Journal persistence boundary. */
export const health = z.object({ status: z.literal("ok") });
