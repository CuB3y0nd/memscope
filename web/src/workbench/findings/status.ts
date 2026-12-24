import { useQueries } from "@tanstack/react-query";
import type { ExperimentReport } from "../../journal/evidence/experiment";
import { findingPath, type FindingEntry } from "../../journal/evidence/finding";
import type {
  InvestigationProgress,
  InvestigationStop,
} from "../../journal/evidence/finding";
import { comparisonQuery } from "../verification/query";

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

const repairStages = {
  approved: { label: "Approved", group: "open" },
  applying: { label: "Applying patch", group: "open" },
  committed: { label: "Awaiting recheck", group: "open" },
  rechecking: { label: "Rechecking", group: "open" },
  verified: { label: "Repair verified", group: "verified" },
  expired: { label: "Approval expired", group: "attention" },
  stale: { label: "Approval outdated", group: "attention" },
  rejected: { label: "Apply rejected", group: "attention" },
  partial: { label: "Partial application", group: "attention" },
  unknown: { label: "Commit unconfirmed", group: "attention" },
  failed: { label: "Recheck failed", group: "attention" },
} satisfies Record<
  NonNullable<ExperimentReport["repair_approval"]>["state"],
  Stage
>;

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
  hypothesis_ready: "Hypothesis ready",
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
    "A proposed question hints at the answer or assumes the disputed fact.",
  ],
  unsupported_task: [
    "Task unsupported",
    "The source lacks enough information to judge a proposed answer.",
  ],
  missing_control: [
    "No separate control",
    "The second task does not test a separate fact the edit should preserve.",
  ],
  inconclusive: [
    "Inconclusive",
    "The recorded checks do not establish whether the edit worked.",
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
    "Both answers passed, but we could not verify comparable use of the edited memory in both copies.",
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
