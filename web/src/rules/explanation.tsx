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

/** Read the source at the exact public approval without starting a check. */
export function ApprovedRule({
  rule,
  showSource = false,
}: {
  rule: CheckRule["rule"];
  showSource?: boolean;
}) {
  const explanation = useQuery({
    queryKey: ["rule-explanation", rule.id, rule.revision],
    queryFn: ({ signal }) =>
      readJournal(
        `specifications/${encodeURIComponent(rule.id)}/${rule.revision}`,
        ruleExplanation,
        signal,
      ),
  });
  if (explanation.isPending) return <Loading>Reading approved rule…</Loading>;
  if (explanation.isError) return <ReadError error={explanation.error} />;
  return (
    <RuleConditions explanation={explanation.data} showSource={showSource} />
  );
}
