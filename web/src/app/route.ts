import { useEffect, useState } from "react";
import { z } from "zod";
import type { JournalReader } from "../journal/client";
import type { JournalPage } from "../journal/use-pages";
import { version, type Version } from "../features/memories/schema";
import { runEvidence, type RunEvidence } from "../features/runs/schema";
import {
  parseEvent,
  parseEventPage,
  timelinePath,
  type Event,
} from "../features/timeline/schema";

/** The selected view and its ordered source, event, run, or version reference parts. */
export type Page = { view: "memories" | "timeline" | "run"; detail: string[] };
/** Data available to an individual workbench view. */
export type Data =
  | { kind: "versions"; values: Version[] }
  | { kind: "version"; version: Version }
  | { kind: "event"; event: Event }
  | { kind: "timeline"; page: JournalPage<Event> }
  | { kind: "run"; run: RunEvidence };

function page(): Page {
  const [, route, ...detail] = location.hash.split("/");
  if (route === "runs") return { view: "run", detail };
  return { view: route === "timeline" ? "timeline" : "memories", detail };
}

/** Follow workbench navigation and remove the listener on unmount. */
export function usePage() {
  const [current, setCurrent] = useState(page);
  useEffect(() => {
    function navigate() {
      setCurrent(page());
    }
    window.addEventListener("hashchange", navigate);
    return () => {
      window.removeEventListener("hashchange", navigate);
    };
  }, []);
  return current;
}

/**
 * Load the validated evidence for the route using its scoped reader.
 *
 * @param route Workbench view and reference parts from the current hash.
 * @param read Session-bound Journal reader.
 * @param signal Cancels the request when the route or session changes.
 * @returns The matching view data after runtime schema validation.
 * @throws {Error} The route is incomplete or its resource cannot be read or parsed.
 */
export async function fetchData(
  route: Page,
  read: JournalReader,
  signal: AbortSignal,
): Promise<Data> {
  const id = route.detail[0];
  const subId = route.detail[1];
  const memories = route.view === "memories";
  let url = memories ? "memories" : timelinePath;
  if (memories && id) url = `memory-versions/${encodeURIComponent(id)}`;
  if (route.view === "timeline" && id && subId)
    url = `events/${encodeURIComponent(id)}/${encodeURIComponent(subId)}?include_runs=true`;
  if (route.view === "run") {
    if (!id || !subId) throw new Error("This run reference is incomplete.");
    url = `runs/${encodeURIComponent(id)}/${encodeURIComponent(subId)}`;
  }
  const body = await read(url, signal);
  if (route.view === "run")
    return { kind: "run", run: runEvidence.parse(body) };
  if (memories) {
    if (id) return { kind: "version", version: version.parse(body) };
    return { kind: "versions", values: z.array(version).parse(body) };
  }
  if (id && subId) return { kind: "event", event: parseEvent(body) };
  return { kind: "timeline", page: parseEventPage(body) };
}
