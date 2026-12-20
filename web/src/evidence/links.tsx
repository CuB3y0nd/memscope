import { Link } from "@tanstack/react-router";
import { ArrowUpRight } from "lucide-react";
import type { ReactNode } from "react";
import type { EvidenceReference } from "../journal/evidence/references";

/** Open authorized evidence without changing the current Workbench view. */
export function EvidenceLink({
  reference,
  children,
}: {
  reference: EvidenceReference;
  children: ReactNode;
}) {
  return (
    <Link
      className="evidence-link"
      to="/workbench"
      search={(current) => ({
        view: current.view,
        finding: current.finding,
        observation: current.observation,
        observationSource: current.observationSource,
        kind: reference.kind,
        id: reference.id,
        ...("source" in reference ? { source: reference.source } : {}),
        ...("through" in reference ? { through: reference.through } : {}),
      })}
    >
      {children}
      <ArrowUpRight aria-hidden="true" size={13} />
    </Link>
  );
}
