import { Disclosure } from "../../ui/disclosure";
import type { CheckResult } from "../../journal/evidence/check";
import { capturedEvent } from "../../journal/evidence/references";
import { ApprovedCheck } from "../../checks/explanation";
import { EvidenceLink } from "../links";

const verdicts = {
  satisfied: "Satisfied",
  violated: "Violated",
  inconclusive: "Inconclusive",
  not_applicable: "Not applicable",
} as const;

/** Inspect an immutable result and open its actual subject. */
export function CheckDetail({ check }: { check: CheckResult }) {
  const undecided =
    check.method === "independent_review" && check.outcome === "inconclusive";
  return (
    <section className="detail-stack">
      <h3>{verdicts[check.outcome]}</h3>
      <p className="text-muted">
        {check.method === "local"
          ? "Checked against recorded facts"
          : "Independently reviewed"}{" "}
        <time dateTime={check.checked_at}>
          {new Date(check.checked_at).toLocaleString()}
        </time>
      </p>
      <div className="detail-stack">
        <h4>{check.check_name}</h4>
        <ApprovedCheck check={check.check} />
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
      {undecided && (
        <section className="detail-stack" aria-label="Review Uncertainty">
          <h4>Review Uncertainty</h4>
          <p>
            The reviewer could not establish whether the requirement was met.
            This result names no specific missing evidence.
          </p>
        </section>
      )}
      {!undecided && check.gaps.length > 0 && (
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
        <Disclosure className="content-field" label="Individual requirements">
          <ol className="reference-list">
            {check.requirements.map((result, index) => (
              <li key={index}>
                Requirement {index + 1}
                {" · "}
                <strong>
                  {result === null
                    ? "Undecided"
                    : result
                      ? "Satisfied"
                      : "Violated"}
                </strong>
              </li>
            ))}
          </ol>
        </Disclosure>
      )}
    </section>
  );
}
