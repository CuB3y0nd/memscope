import { useQuery } from "@tanstack/react-query";
import { readJournal } from "../journal/client";
import {
  ruleExplanation,
  type CheckRule,
  type RuleExplanation,
} from "../journal/evidence/check";
import { Loading, ReadError } from "../ui/status";

/** Display authored conditions or the selected rule with its referenced definitions. */
export function RuleConditions({
  explanation,
  showSource = false,
}: {
  explanation: RuleExplanation;
  showSource?: boolean;
}) {
  if ("statement" in explanation) return <p>{explanation.statement}</p>;
  return showSource || explanation.criteria.length === 0 ? (
    <pre className="recorded-text" tabIndex={0}>
      <code>{explanation.declaration}</code>
    </pre>
  ) : (
    <div className="detail-stack">
      {explanation.criteria.map((criterion) => (
        <p key={criterion}>{criterion}</p>
      ))}
      <details className="content-field">
        <summary>View approved rule source</summary>
        <pre className="recorded-text content-part" tabIndex={0}>
          <code>{explanation.declaration}</code>
        </pre>
      </details>
    </div>
  );
}

/** Read what the exact public approval checks without starting an evaluation. */
export function useRuleExplanation(rule: CheckRule["rule"]) {
  return useQuery({
    queryKey: ["rule-explanation", rule.id, rule.revision],
    queryFn: ({ signal }) =>
      readJournal(
        `checks/approvals/${encodeURIComponent(rule.id)}/${rule.revision}`,
        ruleExplanation,
        signal,
      ),
  });
}

/** Display the definition at an exact public approval. */
export function ApprovedRule({
  rule,
  showSource = false,
}: {
  rule: CheckRule["rule"];
  showSource?: boolean;
}) {
  const explanation = useRuleExplanation(rule);
  if (explanation.isPending) return <Loading>Reading approved rule…</Loading>;
  if (explanation.isError) return <ReadError error={explanation.error} />;
  return (
    <RuleConditions explanation={explanation.data} showSource={showSource} />
  );
}
