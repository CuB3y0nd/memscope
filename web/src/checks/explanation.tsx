import { useQuery } from "@tanstack/react-query";
import { readJournal } from "../journal/client";
import {
  registeredDefinition,
  type CheckApproval,
  type RegisteredDefinition,
} from "../journal/evidence/check";
import { Loading, ReadError } from "../ui/status";

/** Display the exact question in force when the check ran. */
export function CheckQuestion({
  explanation,
}: {
  explanation: RegisteredDefinition;
}) {
  return (
    <p className="max-w-[72ch] whitespace-pre-wrap wrap-anywhere">
      {explanation.statement}
    </p>
  );
}

/** Resolve one historical or current approval without running a check. */
export function useCheckDefinition(check: CheckApproval["check"]) {
  return useQuery({
    queryKey: ["check-definition", check],
    queryFn: ({ signal }) =>
      readJournal(
        `checks/approvals/${encodeURIComponent(check.id)}/${check.revision}`,
        registeredDefinition,
        signal,
      ),
  });
}

/** Read the question in an exact approved revision. */
export function ApprovedCheck({ check }: { check: CheckApproval["check"] }) {
  const definition = useCheckDefinition(check);
  if (definition.isPending) return <Loading>Reading approved check…</Loading>;
  if (definition.isError) return <ReadError error={definition.error} />;
  return <CheckQuestion explanation={definition.data} />;
}
