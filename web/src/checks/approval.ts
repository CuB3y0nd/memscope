import { useQuery } from "@tanstack/react-query";
import { readJournal } from "../journal/client";
import { checkApprovals } from "../journal/evidence/check";

/** Share the currently authorized approvals between check management and check actions. */
export function useApprovedChecks(enabled = true) {
  return useQuery({
    queryKey: ["check-approvals"],
    enabled,
    queryFn: ({ signal }) =>
      readJournal("checks/approvals", checkApprovals, signal),
  });
}

/** Expand separators in an authored check name for human navigation. */
export function checkLabel(name: string): string {
  const words = name.replace(/[_-]+/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}
