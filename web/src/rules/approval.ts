import { skipToken, useQuery } from "@tanstack/react-query";
import { readJournal } from "../journal/client";
import { checkRules } from "../journal/evidence/check";

/** Share the currently authorized approvals between rule management and check actions. */
export function useApprovedRules(enabled = true) {
  return useQuery({
    queryKey: ["check-rules"],
    queryFn: enabled
      ? ({ signal }) => readJournal("checks/approvals", checkRules, signal)
      : skipToken,
  });
}

/** Expand separators in an authored rule name for human navigation. */
export function ruleLabel(name: string): string {
  const words = name.replace(/[_-]+/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}
