import { skipToken, useQuery } from "@tanstack/react-query";
import { readJournal } from "../../journal/client";
import { findingEvidence } from "../../journal/evidence/finding";

/** Read the published excerpts and conversation location for one exact Finding. */
export function useFindingEvidence(selection: string | undefined) {
  return useQuery({
    queryKey: ["finding-evidence", selection],
    queryFn:
      selection === undefined
        ? skipToken
        : ({ signal }) =>
            readJournal(
              `findings/${selection}/evidence`,
              findingEvidence,
              signal,
            ),
  });
}
