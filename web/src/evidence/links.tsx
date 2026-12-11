import { Link } from "@tanstack/react-router";
import { ArrowUpRight } from "lucide-react";
import type { ReactNode } from "react";
import type { EvidenceReference } from "../journal/evidence/references";

/** Open an authorized reference in the single Workspace Inspector. */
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
      to="/workspace"
      search={(current) => ({
        view: current.view ?? "evidence",
        kind: reference.kind,
        id: reference.id,
        ...(reference.kind === "memory" ? {} : { source: reference.source }),
        ...(reference.kind === "run" && reference.through !== undefined
          ? { through: reference.through }
          : {}),
      })}
    >
      {children}
      <ArrowUpRight aria-hidden="true" size={13} />
    </Link>
  );
}
