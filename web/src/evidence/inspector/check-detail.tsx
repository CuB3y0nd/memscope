import type { CheckResult } from "../../journal/evidence/check";
import { capturedEvent } from "../../journal/evidence/references";
import { EvidenceLink } from "../links";

const verdicts = {
  satisfied: "Satisfied",
  violated: "Violated",
  inconclusive: "Inconclusive",
  not_applicable: "Not applicable",
} as const;

const taskOutcomes = {
  completed: "Completed",
  failed: "Failed",
  cancelled: "Cancelled",
} as const;

/** Show the rule verdict and the observed task outcome as separate evidence. */
export function CheckDetail({ check }: { check: CheckResult }) {
  return (
    <section className="detail-stack">
      <h3>{verdicts[check.outcome]}</h3>
      <dl className="details">
        <div>
          <dt>Approved rule</dt>
          <dd className="wrap-anywhere">{check.rule_name}</dd>
        </div>
        <div>
          <dt>Rule revision</dt>
          <dd className="wrap-anywhere">{check.rule_id}</dd>
        </div>
        <div>
          <dt>Observed task outcome</dt>
          <dd>{taskOutcomes[check.observed_outcome]}</dd>
        </div>
        <div>
          <dt>Journal position</dt>
          <dd>{check.through}</dd>
        </div>
        {check.sequence_read && (
          <div>
            <dt>Capture sequence</dt>
            <dd>{check.observed_sequence ?? "Evidence unavailable"}</dd>
          </div>
        )}
        <div>
          <dt>Checked at</dt>
          <dd>
            <time dateTime={check.checked_at}>{check.checked_at}</time>
          </dd>
        </div>
      </dl>
      <EvidenceLink
        reference={capturedEvent(
          check.subject.source_id,
          check.subject.event_id,
        )}
      >
        Open task result event
      </EvidenceLink>
      {check.outcome === "inconclusive" && check.requirements.length === 0 && (
        <p>
          The available evidence could not establish whether the rule applies.
        </p>
      )}
      {check.requirements.length > 0 && (
        <section className="detail-stack" aria-label="Evaluated requirements">
          <h4>Evaluated requirements</h4>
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
        </section>
      )}
    </section>
  );
}
