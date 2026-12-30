import type { ReactNode } from "react";

/** Keep the checked memory beside the evidence used to assess it. */
export function EvidenceComparison({
  memory,
  children,
}: {
  memory: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="evidence-quotes" data-layout="columns">
      <figure>
        <figcaption>Flagged Memory</figcaption>
        {memory}
      </figure>
      <figure>
        <figcaption>Supporting Evidence</figcaption>
        {children}
      </figure>
    </div>
  );
}

/** Label one source inside the supporting evidence. */
export function EvidenceSource({
  label,
  metadata,
  children,
}: {
  label: string;
  metadata?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="finding-evidence-source" role="group" aria-label={label}>
      <div className="finding-evidence-source-label">
        {label}
        {metadata}
      </div>
      {children}
    </div>
  );
}
