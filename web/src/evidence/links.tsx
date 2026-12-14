import { Link, useRouter, useSearch } from "@tanstack/react-router";
import { ArrowUpRight } from "lucide-react";
import { useState, type ReactNode } from "react";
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

/** Copy a route to the selected evidence at the visible boundary when available. */
export function CopyEvidenceLink({
  reference,
}: {
  reference: EvidenceReference;
}) {
  const router = useRouter();
  const { finding, view } = useSearch({ from: "/workspace" });
  const [copied, setCopied] = useState<"ok" | "failed">();
  async function copy() {
    const location = router.buildLocation({
      to: "/workspace",
      search: {
        finding,
        view: view ?? "evidence",
        id: reference.id,
        kind: reference.kind,
        ...("source" in reference ? { source: reference.source } : {}),
        ...("through" in reference ? { through: reference.through } : {}),
      },
    });
    try {
      await navigator.clipboard.writeText(
        new URL(location.href, window.location.origin).href,
      );
      setCopied("ok");
    } catch {
      setCopied("failed");
    }
  }
  return (
    <div className="flex flex-wrap items-center gap-2">
      <button
        type="button"
        className="button quiet"
        onClick={() => {
          void copy();
        }}
      >
        Copy evidence link
      </button>
      {copied && (
        <p role="status" className="text-sm text-muted">
          {copied === "ok"
            ? "Link copied."
            : "Clipboard is unavailable. You can share the current page URL."}
        </p>
      )}
    </div>
  );
}
