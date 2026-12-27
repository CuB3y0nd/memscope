import type { RepairApproval } from "../../journal/evidence/experiment";

type RepairStage = {
  label: string;
  group: "open" | "verified" | "attention";
  message?: string;
};

/** Describe the latest recorded repair step and any action it requires. */
export const repairStages: Record<RepairApproval["state"], RepairStage> = {
  approved: {
    label: "Approved to apply",
    group: "open",
    message: "Waiting for the repair worker.",
  },
  applying: {
    label: "Applying repair",
    group: "open",
    message: "Waiting for the memory backend to confirm the write.",
  },
  committed: { label: "Applied, awaiting recheck", group: "open" },
  rechecking: { label: "Checking the repair", group: "open" },
  recheck_unavailable: {
    label: "Recheck incomplete",
    group: "attention",
    message:
      "The edit was written. Keep the target stopped until its behavior can be verified.",
  },
  verified: { label: "Repair verified", group: "verified" },
  expired: { label: "Approval expired", group: "attention" },
  stale: {
    label: "Approval out of date",
    group: "attention",
    message: "The stored state no longer matches the approved starting point.",
  },
  rejected: {
    label: "Repair blocked",
    group: "attention",
    message: "The starting state failed validation before the edit.",
  },
  partial: {
    label: "Repair partially applied",
    group: "attention",
    message:
      "Keep the target stopped until you verify which changes were written.",
  },
  unknown: {
    label: "Write not confirmed",
    group: "attention",
    message:
      "Keep the target stopped until you verify whether the edit was written.",
  },
  failed: { label: "Repair could not be verified", group: "attention" },
};
