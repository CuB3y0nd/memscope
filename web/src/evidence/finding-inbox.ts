import { queryOptions, useQuery } from "@tanstack/react-query";
import { readJournal } from "../journal/client";
import { findingInbox } from "../journal/evidence/finding";

/** Group observations by their source-local identity. */
export function subjectKey(source: string, event: string) {
  return JSON.stringify([source, event]);
}

/** Read the bounded inbox of currently applicable public Findings. */
export function useFindingInbox(available: boolean) {
  return useQuery({
    enabled: available,
    queryKey: ["findings"],
    queryFn: ({ signal }) => readJournal("findings", findingInbox, signal),
  });
}

/** Resolve current public Findings for an exact source and write. */
export function writeFindingsQuery(source: string, event: string) {
  return queryOptions({
    queryKey: ["write-findings", source, event],
    queryFn: ({ signal }) =>
      readJournal(
        `findings?${new URLSearchParams({ source_id: source, event_id: event })}`,
        findingInbox,
        signal,
      ),
  });
}
