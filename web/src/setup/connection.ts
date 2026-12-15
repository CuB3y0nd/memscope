import { skipToken, useQuery } from "@tanstack/react-query";
import { readJournal } from "../journal/client";
import { eventPage } from "../journal/evidence/event";
import type { CaptureSources } from "../journal/settings";

/** Reopen onboarding only when the Journal contains no app capture evidence. */
export function useAppCapture(sources: CaptureSources | undefined) {
  return useQuery({
    queryKey: [
      "setup-app-capture",
      sources?.backend_source_id,
      sources?.execution_source_id,
    ],
    queryFn: sources
      ? ({ signal }) => hasAppCapture(sources, signal)
      : skipToken,
    staleTime: (query) => (query.state.data === true ? "static" : 0),
  });
}

/** Look beyond imported snapshots using the Journal's bounded, pinned event pages. */
async function hasAppCapture(sources: CaptureSources, signal: AbortSignal) {
  const params = new URLSearchParams({ include_runs: "true", limit: "16" });
  const registered = [sources.backend_source_id, sources.execution_source_id];

  for (;;) {
    const page = await readJournal(`events?${params}`, eventPage, signal);
    if (
      page.events.some(
        ({ source_id, observation }) =>
          registered.includes(source_id) &&
          observation.producer_id !== undefined &&
          observation.producer_epoch !== undefined,
      )
    )
      return true;
    if (!page.next_cursor) return false;
    params.set("after", page.next_cursor);
  }
}
