import { useQuery } from "@tanstack/react-query";
import { readJournal } from "../journal/client";
import { ruleManagement } from "../journal/specifications";

/** Read the open drafts and registered binding sources for this Workbench. */
export function useRuleManagement() {
  return useQuery({
    queryKey: ["rule-management"],
    queryFn: ({ signal }) =>
      readJournal("specifications/management", ruleManagement, signal),
  });
}
