import { useQuery } from "@tanstack/react-query";
import { useLocation } from "@tanstack/react-router";
import { useEffect } from "react";
import { checkLabel } from "../../checks/approval";
import { EvidenceLink } from "../../evidence/links";
import {
  findingPath,
  type FindingDetail,
} from "../../journal/evidence/finding";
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
  const name = checkLabel(finding.check_name);
  const selection = findingPath(finding);
  const comparisons = useQuery({
    ...comparisonQuery(selection),
    enabled: finding.has_comparison,
  });
  const progress =
    current && !finding.has_comparison ? finding.investigation : null;
  const preparation = finding.investigation?.stage;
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
          <div className="finding-meta-source">
            <EvidenceLink reference={{ kind: "check", id: finding.check_id }}>
              {name.toLowerCase() === "memory integrity"
                ? "Memory Integrity"
                : name}
            </EvidenceLink>
            <time dateTime={finding.checked_at}>
              {new Date(finding.checked_at).toLocaleString()}
            </time>
            {!current && <span>Historical Result</span>}
          </div>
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
        {current && <FindingProposal selection={selection} />}
        {finding.has_comparison && (
          <a className="button self-start" href="#repair-tests">
            View comparison
          </a>
        )}
      </section>
      <FindingEvidence detail={detail} />
      {current && progress?.stage === "stopped" && (
        <section className="finding-section" aria-labelledby="finding-stopped">
          <h2 id="finding-stopped">Why Work Stopped</h2>
          <ul className="grid gap-1 text-sm">
            {progress.reasons.map((reason) => (
              <li key={reason}>{reasonText(reason)}</li>
            ))}
          </ul>
        </section>
      )}
      {current && (preparation === undefined || preparation === "prepared") && (
        <div className="finding-section">
          <FindingInvestigation key={selection} selection={selection} />
        </div>
      )}
      {finding.has_comparison && (
        <Verification result={comparisons.data} error={comparisons.error} />
      )}
    </article>
  );
}
