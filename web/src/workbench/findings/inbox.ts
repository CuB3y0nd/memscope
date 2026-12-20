import { useQuery } from "@tanstack/react-query";
import { readJournal } from "../../journal/client";
import { findingInbox } from "../../journal/evidence/finding";

/** Read the bounded inbox of currently applicable public Findings. */
export function useFindingInbox(available: boolean) {
  return useQuery({
    enabled: available,
    queryKey: ["findings"],
    queryFn: ({ signal }) => readJournal("findings", findingInbox, signal),
  });
}
