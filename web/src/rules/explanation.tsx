import { useQuery } from "@tanstack/react-query";
import { readJournal } from "../journal/client";
import {
  ruleExplanation,
  type CheckRule,
  type RuleExplanation,
} from "../journal/evidence/check";
import { Loading, ReadError } from "../ui/status";

/** Display authored criteria and allow inspection of the exact checked declaration. */
export function RuleConditions({
  explanation,
}: {
  explanation: RuleExplanation;
}) {
  return explanation.criteria.length === 0 ? (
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

/** Load the exact public binding through Core without starting a check. */
export function ApprovedRule({ rule }: { rule: CheckRule["rule"] }) {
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
  return <RuleConditions explanation={explanation.data} />;
}
