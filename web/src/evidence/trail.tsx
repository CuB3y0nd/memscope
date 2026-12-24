import type { ReactNode } from "react";
import type { EvidenceReference } from "../journal/evidence/references";
import { EvidenceLink } from "./links";

/** One node in a recorded relationship. A gap marks where the relationship stops. */
export type TrailStep = {
  label: string;
  reference?: EvidenceReference;
  detail?: ReactNode;
  state?: "selected" | "gap";
};

/** Display linked observations in reading order, with native links for navigation. */
export function EvidenceTrail({
  label,
  steps,
}: {
  label: string;
  steps: TrailStep[];
}) {
  return (
    <ol className="evidence-trail" aria-label={label} role="list">
      {steps.map(({ label, reference, detail, state }) => (
        <li key={label} data-state={state}>
          {reference ? (
            <EvidenceLink reference={reference}>{label}</EvidenceLink>
          ) : (
            <span className="font-medium">{label}</span>
          )}
          {detail && <div className="min-w-0 text-muted">{detail}</div>}
        </li>
      ))}
    </ol>
  );
}
