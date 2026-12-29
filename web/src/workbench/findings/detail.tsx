import { useQuery } from "@tanstack/react-query";
import { useLocation } from "@tanstack/react-router";
import { useEffect } from "react";
import { EvidenceLink } from "../../evidence/links";
import {
  findingPath,
  type FindingDetail,
} from "../../journal/evidence/finding";
import { comparisonQuery } from "../verification/query";
import { Verification } from "../verification/verification";
import { ReadError } from "../../ui/status";
import { contextRepairList } from "../../journal/evidence/context-repair";
import { readJournal } from "../../journal/client";
import { ContextRepairExperiments } from "./context-repair";
import { FindingEvidence } from "./evidence";
import { FindingExplanation } from "./explanation";
import { FindingInvestigation } from "./investigation";
import { FindingProposal, useFindingProposal } from "./proposal";
import { comparisonStage, investigationStage, reasonText } from "./status";

/** Show the evidence, investigation and repair decision together for an exact Finding. */
export function FindingCase({ detail }: { detail: FindingDetail }) {
  const { finding, current } = detail;
  const selection = findingPath(finding);
  const proposal = useFindingProposal(selection, current);
  const comparisons = useQuery({
    ...comparisonQuery(selection),
    enabled: finding.has_comparison,
  });
  const contextRepairs = useQuery({
    queryKey: ["context-repairs", selection],
    queryFn: ({ signal }) =>
      readJournal(
        `findings/${selection}/context-repairs`,
        contextRepairList,
        signal,
      ),
    enabled: current && finding.subject_kind === "context_use",
  });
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
              {finding.check_name}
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
        {finding.subject_kind === "context_use" && (
          <div className="memory-error-alert" role="alert">
            <strong>Memory usage error</strong>
            <p>
              The model received the wrong memory context for this request.
              Review the isolated recall patch before applying it.
            </p>
          </div>
        )}
        <FindingExplanation detail={detail} />
        {current && proposal.isError && <ReadError error={proposal.error} />}
        {current && proposal.data && (
          <FindingProposal selection={selection} proposal={proposal.data} />
        )}
        {finding.has_comparison && (
          <a className="button self-start" href="#repair-tests">
            View comparison
          </a>
        )}
      </section>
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
      <FindingEvidence detail={detail} />
      {current && finding.subject_kind === "context_use" && (
        <ContextRepairExperiments
          selection={selection}
          result={contextRepairs.data}
          error={contextRepairs.error}
        />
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
