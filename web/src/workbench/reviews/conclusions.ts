import type { Behavior, Fidelity } from "../../journal/evidence/review";

/** Source accuracy is independent of whether the Agent ever used the record. */
export const sourceLabel = {
  distorted: "Meaning changed",
  supported: "Source supported",
  inconclusive: "Source uncertain",
} satisfies Record<Fidelity, string>;

/** Isolated results confer no authority over the original memory. */
export const repairLabel = {
  untested: "No comparison published",
  not_exercised: "Correction unverified",
  not_reproduced: "Error not consistently reproduced",
  not_recovered: "Correction fell short",
  not_preserved: "Normal task failed",
  inconclusive: "Correction inconclusive",
  recovered: "Correction verified in isolation",
} satisfies Record<Behavior["repair"], string>;

/** Describe the original answers without claiming that similarity proves cause. */
export function answerEffect({ tested, exposed, repeated }: Behavior): string {
  if (!tested) return "Answer impact untested";
  if (!exposed) return "No primary prompt included the original memory";
  if (!repeated) return "No confirmed repetition";
  return `Error repeated in ${String(repeated)} of ${String(tested)} answers`;
}
