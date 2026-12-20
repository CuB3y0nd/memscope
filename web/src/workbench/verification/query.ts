import { queryOptions } from "@tanstack/react-query";
import { readJournal } from "../../journal/client";
import { findingExperiments } from "../../journal/evidence/experiment";

/** Share published comparisons and refresh active repair states across views. */
export function comparisonQuery(finding: string) {
  return queryOptions({
    queryKey: ["findings", finding, "experiments"],
    queryFn: ({ signal }) =>
      readJournal(
        `findings/${finding}/experiments`,
        findingExperiments,
        signal,
      ),
    refetchInterval: (query) =>
      query.state.data?.experiments.some(
        ({ repair_approval }) =>
          repair_approval &&
          ["approved", "applying", "committed", "rechecking"].includes(
            repair_approval.state,
          ),
      )
        ? 30_000
        : false,
  });
}
