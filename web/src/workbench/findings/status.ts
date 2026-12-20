import { useQueries } from "@tanstack/react-query";
import { readJournal } from "../../journal/client";
import type { ExperimentReport } from "../../journal/evidence/experiment";
import { findingPath, type FindingEntry } from "../../journal/evidence/finding";
import { analystProposal } from "../../journal/evidence/proposal";
import { comparisonQuery } from "../verification/query";

/** Filters group related but independently recorded workflow states. */
export const statusGroups = {
  confirmed: "Confirmed",
  open: "Open work",
  approval: "Awaiting approval",
  verified: "Verified",
  attention: "Needs attention",
};

type StatusGroup = keyof typeof statusGroups;

type Stage = { label: string; group: StatusGroup };

const confirmed: Stage = { label: "Confirmed", group: "confirmed" };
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

function comparisonStage(report: ExperimentReport | undefined): Stage {
  if (!report) return comparisonReady;
  if (report.repair_approval) return repairStages[report.repair_approval.state];
  if (report.repair_offer?.declined)
    return { label: "Declined", group: "attention" };
  if (report.repair_offer)
    return { label: "Awaiting approval", group: "approval" };
  switch (report.outcome) {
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

/** Read published workflow evidence using the same query keys as each detail view. */
export function useFindingStages(items: FindingEntry[]) {
  const reports = useQueries({
    queries: items.map((item) => ({
      ...comparisonQuery(findingPath(item)),
      enabled: item.has_comparison,
    })),
  });
  const proposals = useQueries({
    queries: items.map((item) => {
      const ref = findingPath(item);
      return {
        queryKey: ["findings", ref, "proposal"],
        enabled: !item.has_comparison,
        queryFn: ({ signal }) =>
          readJournal(
            `findings/${ref}/proposal`,
            analystProposal.nullable(),
            signal,
          ),
      };
    }),
  });
  return items.map((item, index) => {
    const report = reports[index];
    const proposal = proposals[index];
    const stage = item.has_comparison
      ? comparisonStage(report?.data?.experiments[0])
      : proposal?.data
        ? {
            label: proposal.data.replacement
              ? "Patch proposed"
              : "Hypothesis ready",
            group: "open" as const,
          }
        : confirmed;
    return { item, stage };
  });
}
