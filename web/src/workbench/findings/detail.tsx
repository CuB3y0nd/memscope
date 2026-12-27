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
import { RepairAttempts } from "./repair-attempts";
import { comparisonStage, investigationStage, reasonText } from "./status";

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
  const showProposal = current && !finding.has_comparison;
  const proposal = useFindingProposal(selection, showProposal);
  const progress =
    current && !finding.has_comparison ? finding.investigation : null;
  const reasons = progress?.stage === "stopped" ? progress.reasons : [];
  const taskReviewStopped = reasons.some(
    (reason) =>
      reason === "leading_question" ||
      reason === "unsupported_task" ||
      reason === "missing_control" ||
      reason === "task_review_inconclusive",
  );
  const affectedTask =
    taskReviewStopped ||
    reasons.some(
      (reason) =>
        reason === "answer_not_fixed" ||
        reason === "impact_not_reproduced" ||
        reason === "control_affected_answer_undetermined" ||
        reason === "treatment_affected_answer_undetermined",
    )
      ? proposal.data?.affected_task
      : undefined;
  const normalTask =
    taskReviewStopped ||
    reasons.some(
      (reason) =>
        reason === "normal_task_use_unverified" ||
        reason === "baseline_failed" ||
        reason === "regression" ||
        reason === "control_normal_answer_undetermined" ||
        reason === "treatment_normal_answer_undetermined",
    )
      ? proposal.data?.normal_task
      : undefined;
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
                available={!finding.has_comparison && !finding.investigation}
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
      {showProposal && proposal.isError && (
        <div className="finding-section">
          <ReadError error={proposal.error} />
        </div>
      )}
      {showProposal && proposal.data?.replacement && (
        <FindingProposal
          proposal={proposal.data}
          includeTasks={!affectedTask && !normalTask}
        />
      )}
      {current && progress?.stage === "stopped" && (
        <section className="finding-section" aria-labelledby="finding-stopped">
          <h2 id="finding-stopped">Why Work Stopped</h2>
          {taskReviewStopped && (
            <p className="text-sm">
              Task review stopped the comparison before execution.
            </p>
          )}
          <ul className="grid gap-3 text-sm">
            {reasons.map((reason) => (
              <li key={reason}>{reasonText(reason)}</li>
            ))}
          </ul>
          {(affectedTask || normalTask) && (
            <dl className="stopped-tasks">
              {affectedTask && (
                <div>
                  <dt>
                    {taskReviewStopped
                      ? "Proposed Affected Task"
                      : "Affected Task"}
                  </dt>
                  <dd>{affectedTask}</dd>
                </div>
              )}
              {normalTask && (
                <div>
                  <dt>
                    {taskReviewStopped ? "Proposed Normal Task" : "Normal Task"}
                  </dt>
                  <dd>{normalTask}</dd>
                </div>
              )}
            </dl>
          )}
        </section>
      )}
      {finding.has_comparison && (
        <Verification
          result={comparisons.data}
          error={comparisons.error}
          scope={{
            hasRelatedFindings: related.length > 0,
            ...(concerns ? { concerns } : {}),
          }}
        />
      )}
      <RepairAttempts attempts={detail.repair_attempts} />
      {!transition && <FindingEvidence detail={detail} />}
      {related.length > 0 && (
        <div className="finding-section">
          <RelatedFindings related={related} />
        </div>
      )}
    </article>
  );
}
