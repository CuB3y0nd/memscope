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
  const { uncertainty } = check;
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
      {uncertainty ? (
        <section className="detail-stack">
          <h4>What Couldn’t Be Verified</h4>
          <p>{uncertainty.explanation}</p>
          <dl className="grid gap-3">
            <div className="rounded-md border border-rule px-3 py-2.5">
              <dt className="mb-1 text-sm font-medium text-muted">
                Source Evidence
              </dt>
              {uncertainty.source_excerpts.map((excerpt, index) => (
                <dd
                  key={`${String(index)}:${excerpt}`}
                  className="leading-relaxed wrap-anywhere"
                >
                  {excerpt}
                </dd>
              ))}
            </div>
            <div className="rounded-md border border-rule px-3 py-2.5">
              <dt className="mb-1 text-sm font-medium text-muted">
                Stored Memory
              </dt>
              <dd className="leading-relaxed wrap-anywhere">
                {uncertainty.stored_excerpt}
              </dd>
            </div>
          </dl>
        </section>
      ) : (
        check.gaps.length > 0 && (
          <section className="detail-stack">
            <h4>Evidence Gaps</h4>
            <ul className="reference-list">
              {check.gaps.map((gap) => (
                <li key={gap}>{gap}</li>
              ))}
            </ul>
          </section>
        )
      )}
      <section className="detail-stack">
        <h4>{check.check_name}</h4>
        <ApprovedCheck check={check.check} />
      </section>
      <EvidenceLink
        reference={capturedEvent(
          check.subject.source_id,
          check.subject.event_id,
          check.through,
        )}
      >
        Open observed event
      </EvidenceLink>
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
