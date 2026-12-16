import { useQuery } from "@tanstack/react-query";
import { readJournal } from "../../journal/client";
import { journalEvent } from "../../journal/evidence/event";

/** Load one immutable, source-scoped event through the current read grant. */
export function useFindingObservation(source: string, id: string) {
  return useQuery({
    queryKey: ["finding-observation", source, id],
    queryFn: ({ signal }) =>
      readJournal(
        `events/${encodeURIComponent(source)}/${encodeURIComponent(id)}`,
        journalEvent,
        signal,
      ),
  });
}
