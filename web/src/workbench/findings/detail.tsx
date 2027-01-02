import { useQuery } from "@tanstack/react-query";
import { useLocation } from "@tanstack/react-router";
import { useEffect } from "react";
import { writeFindingsQuery } from "../../evidence/finding-inbox";
import { reviewText } from "../../evidence/finding-title";
import { EvidenceLink } from "../../evidence/links";
import {
  findingPath,
  type FindingDetail,
} from "../../journal/evidence/finding";
import { comparisonQuery } from "../verification/query";
import { Verification } from "../verification/verification";
import { ReadError } from "../../ui/status";
import { FindingEvidence } from "./evidence";
import { FindingExplanation, FindingRationale } from "./explanation";
import { FindingInvestigation } from "./investigation";
import { StateTransitionEvidence } from "./state-transition";
import { FindingProposal, useFindingProposal } from "./proposal";
import { RelatedFindings } from "./related";
import { RepairBacktrace } from "./repair-backtrace";
import {
  comparisonStage,
  investigationStage,
  revisionStoppedAtTaskReview,
} from "./status";

/** Show the evidence, investigation and repair decision together for an exact Finding. */
export function FindingCase({ detail }: { detail: FindingDetail }) {
  const { finding, current, transition } = detail;
  const selection = findingPath(finding);
  const sameWrite = useQuery({
    ...writeFindingsQuery(finding.subject.source_id, finding.subject.event_id),
    enabled: finding.subject_kind === "mutation",
  });
  const related =
    sameWrite.data?.findings.filter(({ id }) => id !== finding.id) ?? [];
  const explanation = detail.explanation;
  const usageRepair = detail.usage_repair;
  const concerns = explanation
    ? [
        {
          headline: reviewText(explanation.reason).headline,
          evidenceNeeded: null,
        },
        ...(explanation.concerns ?? []).map((concern) => ({
          headline: concern.headline,
          evidenceNeeded: concern.evidence_needed,
        })),
      ]
    : undefined;
  const comparisons = useQuery({
    ...comparisonQuery(selection),
    enabled: finding.has_comparison,
  });
  const latestComparison = comparisons.data?.experiments[0];
  const progress =
    current && !finding.has_comparison ? finding.investigation : null;
  const reasons = progress?.stage === "stopped" ? progress.reasons : [];
  const lastAttempt = detail.repair_attempts.at(-1);
  const attemptOwnsStop =
    reasons.length > 0 &&
    reasons.every((reason) => lastAttempt?.stops.includes(reason));
  const showProposal =
    current &&
    !usageRepair &&
    !finding.has_comparison &&
    !reasons.includes("no_proposal") &&
    !(attemptOwnsStop && lastAttempt?.evidence);
  const readProposal = showProposal || revisionStoppedAtTaskReview(reasons);
  const proposal = useFindingProposal(selection, readProposal);
  const stage = finding.has_comparison
    ? comparisonStage(latestComparison)
    : progress && investigationStage(progress);
  const hash = useLocation({ select: (location) => location.hash });

  useEffect(() => {
    if (!hash) return;
    document.getElementById(hash)?.scrollIntoView({ block: "start" });
  }, [hash, selection, comparisons.isSuccess, proposal.isSuccess]);

  return (
    <article className="finding-case" aria-label="Finding investigation">
      <section
        className="surface finding-section finding-lead"
        aria-label="Finding summary"
      >
        <div className="finding-meta">
          <div className="finding-meta-source">
            <EvidenceLink reference={{ kind: "check", id: finding.check_id }}>
              {finding.check_name}
            </EvidenceLink>
            <span>Violation confirmed</span>
            <time dateTime={finding.checked_at}>
              {new Date(finding.checked_at).toLocaleString()}
            </time>
            {!current && <span>Historical Result</span>}
          </div>
          <div className="flex flex-wrap items-center gap-3">
            {stage && (
              <span
                className="finding-stage"
                data-stage={stage.group}
                role="status"
              >
                {stage.label}
              </span>
            )}
            {current && (
              <FindingInvestigation
                key={selection}
                selection={selection}
                available={
                  !usageRepair &&
                  !finding.has_comparison &&
                  !finding.investigation
                }
              />
            )}
          </div>
        </div>
        {transition ? (
          <>
            <FindingRationale explanation={explanation} />
            <StateTransitionEvidence
              finding={finding}
              scope={transition}
              explanation={explanation}
            />
          </>
        ) : (
          <FindingExplanation detail={detail} />
        )}
      </section>
      {readProposal && proposal.isError && (
        <div className="finding-section">
          <ReadError error={proposal.error} />
        </div>
      )}
      {showProposal &&
        proposal.data &&
        Boolean(
          proposal.data.replacement || proposal.data.related_edits?.length,
        ) && (
          <FindingProposal
            proposal={proposal.data}
            includeTasks={!reasons.length}
            finding={finding}
          />
        )}
      {finding.has_comparison && (
        <Verification
          result={comparisons.data}
          error={comparisons.error}
          scope={{
            hasRelatedFindings: related.length > 0,
            current,
            ...(concerns ? { concerns } : {}),
          }}
          usageRepair={usageRepair}
        />
      )}
      {!usageRepair && !finding.has_comparison && (
        <RepairBacktrace
          finding={finding}
          attempts={detail.repair_attempts}
          stop={attemptOwnsStop ? [] : reasons}
          proposal={readProposal && reasons.length ? proposal.data : undefined}
        />
      )}
      {(!transition || transition.replacement_version_id) && (
        <FindingEvidence detail={detail} />
      )}
      {related.length > 0 && (
        <div className="finding-section">
          <RelatedFindings related={related} />
        </div>
      )}
    </article>
  );
}
