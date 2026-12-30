import * as Tabs from "@radix-ui/react-tabs";
import { EvidenceLink } from "../../evidence/links";
import type {
  AnswerTrace,
  ComparedAnswers,
} from "../../journal/evidence/experiment";
import type {
  FindingDetail,
  InvestigationStop,
} from "../../journal/evidence/finding";
import type { AnalystProposal } from "../../journal/evidence/proposal";
import { capturedEvent } from "../../journal/evidence/references";
import { PairedAnswers } from "../verification/answers";
import { TestedMemoryChanges } from "../verification/memory-changes";
import { AnswerBasis } from "./answer-basis";
import {
  investigationStage,
  primaryStop,
  reasonText,
  revisionStoppedAtTaskReview,
} from "./status";

type Attempt = FindingDetail["repair_attempts"][number];
type Finding = FindingDetail["finding"];
type Tasks = Pick<AnalystProposal, "affected_task" | "normal_task">;

const frameLabels = {
  analyst: "Analyst Investigation",
  review: "Task Review",
  execution: "Copy Execution",
  modelInput: "Model Input",
  memory: "Memory State",
  affected: "Affected Task",
  normal: "Normal Task",
  comparison: "Comparison",
  interrupted: "Interrupted Work",
  finding: "Original Finding",
};
type Frame = keyof typeof frameLabels;

const stopFrame = {
  no_proposal: "analyst",
  leading_question: "review",
  missing_control: "review",
  unsupported_task: "review",
  task_review_inconclusive: "review",
  execution_timed_out: "execution",
  control_capture_incomplete: "execution",
  treatment_capture_incomplete: "execution",
  comparison_use_unverified: "modelInput",
  state_not_reproduced: "memory",
  state_not_fixed: "memory",
  state_review_out_of_scope: "memory",
  control_state_review_out_of_scope: "memory",
  treatment_state_review_out_of_scope: "memory",
  control_state_undetermined: "memory",
  treatment_state_undetermined: "memory",
  state_review_evidence_limit: "memory",
  impact_not_reproduced: "affected",
  answer_not_fixed: "affected",
  control_affected_answer_undetermined: "affected",
  treatment_affected_answer_undetermined: "affected",
  baseline_failed: "normal",
  regression: "normal",
  normal_task_use_unverified: "normal",
  control_normal_answer_undetermined: "normal",
  treatment_normal_answer_undetermined: "normal",
  inconclusive: "comparison",
  interrupted: "interrupted",
} satisfies Record<InvestigationStop, Frame>;

type Run = {
  id: string;
  label: string;
  reasons: InvestigationStop[];
  attempt?: Attempt;
  tasks?: Tasks | undefined;
};

/** Start at the recorded failure and let the operator inspect its related evidence. */
export function RepairBacktrace({
  finding,
  attempts,
  stop,
  proposal,
}: {
  finding: Finding;
  attempts: Attempt[];
  stop: InvestigationStop[];
  proposal: Tasks | null | undefined;
}) {
  const failedAttempts = attempts.filter(({ stops }) => stops.length);
  const runs: Run[] = failedAttempts.map((attempt) => ({
    id: attempt.experiment,
    label: `Run ${String(attempt.execution)}`,
    reasons: attempt.stops,
    attempt,
    tasks:
      !stop.length && attempt === failedAttempts.at(-1)
        ? (proposal ?? undefined)
        : undefined,
  }));
  if (stop.length) {
    runs.push({
      id: "current",
      label: "Latest Stop",
      reasons: stop,
      tasks: proposal ?? undefined,
    });
  }
  const latest = runs.at(-1);
  if (!latest) return null;

  return (
    <section
      className="finding-section repair-backtrace"
      aria-labelledby="repair-backtrace"
    >
      <Tabs.Root key={latest.id} defaultValue={latest.id}>
        <header className="backtrace-header">
          <h2 id="repair-backtrace">Repair Backtrace</h2>
          {runs.length > 1 && (
            <Tabs.List className="backtrace-runs" aria-label="Repair runs">
              {runs.map(({ id, label }) => (
                <Tabs.Trigger key={id} value={id}>
                  {label}
                </Tabs.Trigger>
              ))}
            </Tabs.List>
          )}
        </header>
        {runs.map((run) => (
          <Tabs.Content key={run.id} value={run.id}>
            <TraceFrames finding={finding} run={run} />
          </Tabs.Content>
        ))}
      </Tabs.Root>
    </section>
  );
}

function TraceFrames({ finding, run }: { finding: Finding; run: Run }) {
  const { reasons, attempt, tasks } = run;
  const evidence = attempt?.evidence;
  const abstained = reasons[0] === "no_proposal";
  const blockedRevision = revisionStoppedAtTaskReview(reasons);
  const failedConditions = blockedRevision ? reasons.slice(0, -1) : reasons;
  const primary = primaryStop(failedConditions);
  const failed = new Map<Frame, InvestigationStop[]>();
  for (const reason of [
    primary,
    ...failedConditions.filter((item) => item !== primary),
  ]) {
    const frame = blockedRevision
      ? "review"
      : abstained
        ? "analyst"
        : stopFrame[reason];
    const prior = failed.get(frame) ?? [];
    failed.set(frame, [...prior, reason]);
  }
  const frames = new Set<Frame>(failed.keys());
  if (evidence || (tasks && !failed.has("review"))) {
    frames.add("affected");
    frames.add("normal");
  }
  if (evidence) frames.add("memory");
  frames.add("finding");

  return (
    <Tabs.Root
      key={reasons.join("/")}
      defaultValue={failed.keys().next().value ?? "finding"}
      orientation="vertical"
      className="backtrace-layout"
    >
      <Tabs.List
        aria-label="Repair backtrace frames"
        className="backtrace-rail"
      >
        {Array.from(frames, (frame) => (
          <Tabs.Trigger
            key={frame}
            value={frame}
            data-blocked={failed.has(frame)}
          >
            <span aria-hidden="true" className="backtrace-node" />
            <span>{frameLabels[frame]}</span>
            <span className="backtrace-marker">
              {failed.has(frame)
                ? "Blocked"
                : frame === "finding"
                  ? "Confirmed"
                  : evidence
                    ? "Recorded"
                    : "Proposed"}
            </span>
          </Tabs.Trigger>
        ))}
      </Tabs.List>
      {Array.from(frames, (frame) => {
        const stops = failed.get(frame) ?? [];
        const reasonDetails =
          evidence?.answer_trace?.corrected.review && frame === "affected"
            ? stops.filter((stop) => stop !== "answer_not_fixed")
            : stops;
        return (
          <Tabs.Content key={frame} value={frame} className="backtrace-panel">
            <h3>
              {stops.length
                ? investigationStage({ stage: "stopped", reasons: stops }).label
                : frameLabels[frame]}
            </h3>
            {reasonDetails.length > 0 && (
              <StopReasons
                reasons={reasonDetails}
                abstained={abstained}
                stateGap={attempt?.state_gap}
              />
            )}
            {frame === "review" && blockedRevision && (
              <p className="finding-rationale">
                The reviewer requested a revision. No revised proposal was
                recorded, so the comparison did not run.
              </p>
            )}
            {frame === "finding" && (
              <div className="backtrace-links">
                <EvidenceLink
                  reference={{ kind: "check", id: finding.check_id }}
                >
                  Open Independent Check
                </EvidenceLink>
                <EvidenceLink
                  reference={capturedEvent(
                    finding.subject.source_id,
                    finding.subject.event_id,
                    finding.through,
                  )}
                >
                  Open Checked Observation
                </EvidenceLink>
              </div>
            )}
            {frame === "review" && tasks && (
              <dl className="backtrace-tasks">
                <div>
                  <dt>
                    {blockedRevision
                      ? "Affected Task in Earlier Proposal"
                      : "Proposed Affected Task"}
                  </dt>
                  <dd>{tasks.affected_task}</dd>
                </div>
                <div>
                  <dt>
                    {blockedRevision
                      ? "Normal Task in Earlier Proposal"
                      : "Proposed Normal Task"}
                  </dt>
                  <dd>{tasks.normal_task}</dd>
                </div>
              </dl>
            )}
            {frame === "memory" && evidence && (
              <TestedMemoryChanges evidence={evidence} />
            )}
            {frame === "affected" && (
              <TaskEvidence
                answers={evidence?.affected}
                task={tasks?.affected_task}
                trace={evidence?.answer_trace}
                initialCopy={
                  stops.includes("impact_not_reproduced")
                    ? "original"
                    : "corrected"
                }
              />
            )}
            {frame === "normal" && (
              <TaskEvidence
                answers={evidence?.normal}
                task={tasks?.normal_task}
              />
            )}
          </Tabs.Content>
        );
      })}
    </Tabs.Root>
  );
}

function TaskEvidence({
  answers,
  task,
  trace,
  initialCopy = "corrected",
}: {
  answers: ComparedAnswers | undefined;
  task: string | undefined;
  trace?: AnswerTrace | undefined;
  initialCopy?: keyof AnswerTrace;
}) {
  if (!answers && !task) return null;
  return (
    <div className="backtrace-task">
      <h4>{answers?.task ?? task}</h4>
      {trace && <AnswerBasis trace={trace} initialCopy={initialCopy} />}
      {answers && <PairedAnswers evidence={answers} />}
    </div>
  );
}

function StopReasons({
  reasons,
  abstained,
  stateGap,
}: {
  reasons: InvestigationStop[];
  abstained: boolean;
  stateGap: Attempt["state_gap"];
}) {
  const displayed =
    abstained && reasons.length > 1
      ? reasons.filter((reason) => reason !== "no_proposal")
      : reasons;
  return (
    <ul className="backtrace-reasons finding-rationale">
      {displayed.map((reason) => (
        <li key={reason}>
          {reason === "treatment_state_undetermined" && stateGap ? (
            <>
              The reviewer could not verify{" "}
              {
                {
                  timing: "the timing",
                  scope: "who or what it applies to",
                  attribution: "who reported or authorized it",
                  source_support: "the source for this claim",
                }[stateGap.kind]
              }{" "}
              in the edited memory’s wording <q>{stateGap.excerpt}</q>.
            </>
          ) : (
            reasonText(reason, abstained)
          )}
        </li>
      ))}
    </ul>
  );
}
