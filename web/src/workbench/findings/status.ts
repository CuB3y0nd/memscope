import { useQueries } from "@tanstack/react-query";
import type { ExperimentReport } from "../../journal/evidence/experiment";
import { findingPath, type FindingEntry } from "../../journal/evidence/finding";
import type {
  InvestigationProgress,
  InvestigationStop,
} from "../../journal/evidence/finding";
import { comparisonQuery } from "../verification/query";
import { repairStages } from "../verification/repair-state";

/** Filters group related but independently recorded workflow states. */
export const statusGroups = {
  flagged: "Flagged",
  open: "Open work",
  approval: "Awaiting approval",
  verified: "Verified",
  attention: "Needs attention",
};

type StatusGroup = keyof typeof statusGroups;

type Stage = { label: string; group: StatusGroup };

const flagged: Stage = { label: "Flagged", group: "flagged" };
const comparisonReady: Stage = { label: "Comparison ready", group: "open" };

/** Present the comparison and target-repair states from their actual receipts. */
export function comparisonStage(report: ExperimentReport | undefined): Stage {
  if (!report) return comparisonReady;
  return comparisonWorkflow(
    report.outcome,
    report.repair_approval?.state ?? null,
    report.repair_offer?.declined
      ? "declined"
      : report.repair_offer
        ? "ready"
        : null,
  );
}

/** Reuse comparison labels where only the current workflow state is needed. */
export function comparisonWorkflow(
  outcome: ExperimentReport["outcome"],
  repair: keyof typeof repairStages | null,
  offer: "ready" | "declined" | null,
): Stage {
  if (repair) return repairStages[repair];
  if (offer === "declined") return { label: "Declined", group: "attention" };
  if (offer === "ready")
    return { label: "Awaiting approval", group: "approval" };
  switch (outcome) {
    case "passed":
      return comparisonReady;
    case "control_not_reproduced":
      return { label: "Impact not reproduced", group: "attention" };
    case "inconclusive":
      return { label: "Inconclusive", group: "attention" };
    case "not_met":
      return { label: "Verification failed", group: "attention" };
  }
}

/** Keep a confirmed Finding visible when no investigation has started. */
export function findingWorkflow(progress: InvestigationProgress | null): Stage {
  return progress ? investigationStage(progress) : flagged;
}

const active = {
  prepared: "Prepared",
  investigating: "Investigating",
  hypothesis_ready: "No repair proposed",
  patch_proposed: "Patch proposed",
  reviewing_tasks: "Reviewing tasks",
  awaiting_comparison: "Ready for testing",
  comparing: "Comparing copies",
  evaluating: "Checking results",
} satisfies Record<Exclude<InvestigationProgress["stage"], "stopped">, string>;

const stops = {
  no_proposal: [
    "No proposal",
    "The Analyst finished without submitting a supported change.",
  ],
  leading_question: [
    "Leading question",
    "The reviewer found a question that suggests an answer or assumes a disputed fact.",
  ],
  unsupported_task: [
    "Task unsupported",
    "The reviewer could not establish an expected answer from the recorded source.",
  ],
  missing_control: [
    "No separate control",
    "The reviewer could not establish a separate fact for the normal task to protect.",
  ],
  inconclusive: [
    "Inconclusive",
    "The available evidence could not verify the comparison.",
  ],
  task_review_inconclusive: [
    "Inconclusive",
    "The reviewer could not establish what the experiment needed to prove.",
  ],
  control_capture_incomplete: [
    "Inconclusive",
    "The original copy’s recording is incomplete.",
  ],
  treatment_capture_incomplete: [
    "Inconclusive",
    "The edited copy’s recording is incomplete.",
  ],
  control_state_undetermined: [
    "Inconclusive",
    "The memory state could not be verified on the original copy.",
  ],
  treatment_state_undetermined: [
    "Inconclusive",
    "The memory state could not be verified on the edited copy.",
  ],
  control_affected_answer_undetermined: [
    "Inconclusive",
    "The affected task’s answer could not be verified on the original copy.",
  ],
  treatment_affected_answer_undetermined: [
    "Inconclusive",
    "The affected task’s answer could not be verified on the edited copy.",
  ],
  control_normal_answer_undetermined: [
    "Inconclusive",
    "The normal task’s answer could not be verified on the original copy.",
  ],
  treatment_normal_answer_undetermined: [
    "Inconclusive",
    "The normal task’s answer could not be verified on the edited copy.",
  ],
  state_not_reproduced: [
    "State not reproduced",
    "The original copy already passed the memory check.",
  ],
  impact_not_reproduced: [
    "Impact not reproduced",
    "The original answer already met the requirement.",
  ],
  baseline_failed: [
    "Baseline failed",
    "The normal task already failed on the original copy. It cannot establish that the edit preserves working answers.",
  ],
  normal_task_use_unverified: [
    "Normal task needs evidence",
    "The normal task did not show comparable use of the edited memory in both copies.",
  ],
  comparison_use_unverified: [
    "Copies not comparable",
    "The affected model requests could not be matched to the same use of the edited memory.",
  ],
  execution_timed_out: [
    "Execution timed out",
    "An isolated copy did not finish before the local execution deadline.",
  ],
  state_not_fixed: [
    "Memory still fails",
    "The edited memory state still fails the check.",
  ],
  answer_not_fixed: [
    "Edited answer failed check",
    "The independent check rejected the affected task’s answer from the edited copy.",
  ],
  regression: [
    "Regression",
    "The normal answer passed on the original copy and failed after the edit.",
  ],
  interrupted: [
    "Interrupted",
    "The worker stopped before completing its next step.",
  ],
} satisfies Record<InvestigationStop, [string, string]>;

/** A failed trial leaves the original evidence available to investigate. */
export function investigationStage(progress: InvestigationProgress): Stage {
  if (progress.stage !== "stopped")
    return { label: active[progress.stage], group: "open" };
  return {
    label: stops[progress.reasons[0] ?? "inconclusive"][0],
    group: "attention",
  };
}

/** Explain the failed condition without exposing private reviewer inputs. */
export function reasonText(reason: InvestigationStop) {
  return stops[reason][1];
}

/** Only published experiments need an extra read for the latest approval. */
export function useFindingStages(items: FindingEntry[]) {
  const reports = useQueries({
    queries: items.map((item) => ({
      ...comparisonQuery(findingPath(item)),
      enabled: item.has_comparison,
    })),
  });
  return items.map((item, index) => {
    const stage = item.has_comparison
      ? comparisonStage(reports[index]?.data?.experiments[0])
      : findingWorkflow(item.investigation);
    return { item, stage };
  });
}
