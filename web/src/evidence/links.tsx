import { Link } from "@tanstack/react-router";
import { ArrowUpRight } from "lucide-react";
import type { ReactNode } from "react";
import type { EvidenceReference } from "../journal/evidence/references";

/** Open an authorized reference in the single Workspace Inspector. */
export function EvidenceLink({
  reference,
  children,
  fallbackView = "evidence",
}: {
  reference: EvidenceReference;
  children: ReactNode;
  fallbackView?: "overview" | "evidence";
}) {
  return (
    <Link
      className="evidence-link"
      to="/workspace"
      search={(current) => ({
        view: current.view ?? fallbackView,
        finding: current.finding,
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
