import { Link, useLocation } from "@tanstack/react-router";
import { ArrowUpRight } from "lucide-react";
import type { ReactNode } from "react";
import type { EvidenceReference } from "../journal/evidence/references";

/** Open authorized evidence in place, optionally using a selectable list row. */
export function EvidenceLink({
  reference,
  children,
  row,
}: {
  reference: EvidenceReference;
  children: ReactNode;
  row?: { label: string; description: string | undefined };
}) {
  const { path, selected } = useLocation({
    select: ({ pathname, search }) => ({
      path: pathname,
      selected:
        row !== undefined &&
        search["kind"] === reference.kind &&
        search["id"] === reference.id &&
        (!("source" in reference) || search["source"] === reference.source),
    }),
  });
  const to = path === "/findings" || path === "/traces" ? path : "/workbench";
  return (
    <Link
      className={row ? "evidence-row" : "evidence-link"}
      aria-label={row?.label}
      aria-description={row?.description}
      aria-current={selected ? "true" : undefined}
      data-selected={selected || undefined}
      to={to}
      search={(current) => ({
        view: current.view,
        trace: current.trace,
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
      {!row && <ArrowUpRight aria-hidden="true" size={13} />}
    </Link>
  );
}
