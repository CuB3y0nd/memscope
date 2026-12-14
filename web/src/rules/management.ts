import { skipToken, useQuery } from "@tanstack/react-query";
import { useCanManageRules } from "../app/session-context";
import { readJournal } from "../journal/client";
import { ruleManagement } from "../journal/specifications";

/** Only authorized managers can fetch draft summaries and real source choices. */
export function useRuleManagement() {
  const allowed = useCanManageRules();
  return useQuery({
    queryKey: ["rule-management"],
    queryFn: allowed
      ? ({ signal }) =>
          readJournal("specifications/management", ruleManagement, signal)
      : skipToken,
  });
}
