import { useQuery } from "@tanstack/react-query";
import { useLocation } from "@tanstack/react-router";
import { useEffect } from "react";
import { checkLabel } from "../../checks/approval";
import {
  findingPath,
  type FindingDetail,
} from "../../journal/evidence/finding";
import { Disclosure } from "../../ui/disclosure";
import { comparisonQuery } from "../verification/query";
import { Verification } from "../verification/verification";
import { FindingEvidence } from "./evidence";
import { FindingExplanation } from "./explanation";
import { FindingInvestigation } from "./investigation";
import { FindingProposal } from "./proposal";
import { comparisonStage, investigationStage, reasonText } from "./status";

/** Show the evidence, investigation and repair decision together for an exact Finding. */
export function FindingCase({ detail }: { detail: FindingDetail }) {
  const { finding, current } = detail;
  const selection = findingPath(finding);
  const comparisons = useQuery({
    ...comparisonQuery(selection),
    enabled: finding.has_comparison,
  });
  const progress =
    current && !finding.has_comparison ? finding.investigation : null;
  const stage = finding.has_comparison
    ? comparisonStage(comparisons.data?.experiments[0])
    : progress && investigationStage(progress);
  const hash = useLocation({ select: (location) => location.hash });

  useEffect(() => {
    if (!hash) return;
    document.getElementById(hash)?.scrollIntoView({ block: "start" });
  }, [hash, selection, comparisons.isSuccess]);

  return (
    <article
      className="surface finding-case"
      aria-label="Finding investigation"
    >
      <section
        className="finding-section finding-lead"
        id="finding-assessment"
        aria-label="Finding summary"
      >
        <div className="finding-meta">
          <p>
            {checkLabel(finding.check_name)}
            {" · "}
            <time dateTime={finding.checked_at}>
              {new Date(finding.checked_at).toLocaleString()}
            </time>
            {!current && " · Historical result"}
          </p>
          {stage && (
            <span
              className="finding-stage"
              data-stage={stage.group}
              role="status"
            >
              {stage.label}
            </span>
          )}
        </div>
        <FindingExplanation detail={detail} />
        {finding.has_comparison && (
          <a className="button self-start" href="#repair-tests">
            View comparison
          </a>
        )}
      </section>
      <FindingEvidence detail={detail} />
      {finding.has_comparison && (
        <Verification
          result={comparisons.data}
          error={comparisons.error}
          subject={finding.subject_kind}
        />
      )}
      {current && (
        <section className="finding-section" aria-label="Investigation">
          {progress?.stage === "stopped" && (
            <section className="detail-stack" aria-label="Why work stopped">
              <h2>Why work stopped</h2>
              <ul className="grid gap-1 text-sm">
                {progress.reasons.map((reason) => (
                  <li key={reason}>{reasonText(reason)}</li>
                ))}
              </ul>
            </section>
          )}
          {finding.has_comparison ? (
            <Disclosure
              className="content-field"
              label="Analyst hypothesis and test plan"
            >
              <div className="content-part">
                <FindingProposal selection={selection} />
              </div>
            </Disclosure>
          ) : (
            <FindingProposal selection={selection} />
          )}
          <FindingInvestigation key={selection} selection={selection} />
        </section>
      )}
    </article>
  );
}
