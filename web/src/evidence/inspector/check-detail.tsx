import type { CheckResult } from "../../journal/evidence/check";
import { capturedEvent } from "../../journal/evidence/references";
import { ruleLabel } from "../../rules/approval";
import { ApprovedRule } from "../../rules/explanation";
import { EvidenceLink } from "../links";

const verdicts = {
  satisfied: "Satisfied",
  violated: "Violated",
  inconclusive: "Inconclusive",
  not_applicable: "Not applicable",
} as const;

/** Inspect an immutable result and open its actual subject. */
export function CheckDetail({ check }: { check: CheckResult }) {
  return (
    <section className="detail-stack">
      <h3>{verdicts[check.outcome]}</h3>
      <div className="detail-stack">
        <h4>{ruleLabel(check.rule_name)}</h4>
        <ApprovedRule rule={check.rule} />
      </div>
      <EvidenceLink
        reference={capturedEvent(
          check.subject.source_id,
          check.subject.event_id,
          check.through,
        )}
      >
        Open observed event
      </EvidenceLink>
      {check.gaps.length > 0 && (
        <section className="detail-stack">
          <h4>Evidence gaps</h4>
          <ul className="reference-list">
            {check.gaps.map((gap) => (
              <li key={gap}>{gap}</li>
            ))}
          </ul>
        </section>
      )}
      {check.requirements.length > 1 && (
        <details className="content-field">
          <summary>Individual requirements</summary>
          <ol className="reference-list">
            {check.requirements.map((result, index) => (
              <li key={index}>
                Requirement {index + 1}
                {" · "}
                <strong>
                  {result === null
                    ? "Evidence unavailable"
                    : result
                      ? "Satisfied"
                      : "Violated"}
                </strong>
              </li>
            ))}
          </ol>
        </details>
      )}
      <details className="content-field">
        <summary>Check history</summary>
        <dl className="details">
          <div>
            <dt>Rule revision</dt>
            <dd>{check.rule.revision}</dd>
          </div>
          {check.input && (
            <div>
              <dt>Reference revision</dt>
              <dd>{check.input.revision}</dd>
            </div>
          )}
          <div>
            <dt>Journal position</dt>
            <dd>{check.through}</dd>
          </div>
          <div>
            <dt>Checked at</dt>
            <dd>
              <time dateTime={check.checked_at}>
                {new Date(check.checked_at).toLocaleString()}
              </time>
            </dd>
          </div>
        </dl>
      </details>
    </section>
  );
}
