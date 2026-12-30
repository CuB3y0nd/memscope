import { Link, useLocation } from "@tanstack/react-router";
import { FileText, Layers2 } from "lucide-react";
import { findingPath } from "../../journal/evidence/finding";
import type { LineageChange } from "../../journal/evidence/memory";
import {
  capturedEvent,
  capturedMemory,
} from "../../journal/evidence/references";
import { ReceiptTime } from "../activity/receipt-time";
import { EvidenceLink } from "../links";

function Capture({
  version,
  node,
  from,
  label,
}: {
  version: LineageChange["earlier"];
  node: string;
  from?: string;
  label: string;
}) {
  return (
    <li className="lineage-node" data-node={node} data-from-withdrawal={from}>
      <div className="revision-meta">
        <div className="lineage-label">
          <Layers2 size={14} aria-hidden="true" />
          <EvidenceLink reference={capturedMemory(version.version_id)}>
            {label}
          </EvidenceLink>
        </div>
        {version.session_id && <span>{version.session_id}</span>}
        <ReceiptTime value={version.received_at} compact />
      </div>
    </li>
  );
}

/** Show the recorded notice between separate memory records in write order. */
export function WithdrawalNodes({
  change,
  anchor,
}: {
  change: LineageChange;
  anchor: string;
}) {
  const { earlier, replacement, notice, finding } = change;
  const findingId = findingPath(finding);
  const currentFinding = useLocation({
    select: ({ search }) => search["finding"],
  });
  const atReplacement = replacement.version_id === anchor;
  const node = `notice-${finding.id}-${finding.revision}`;
  const earlierNode = `${node}-earlier`;
  return (
    <>
      {atReplacement && (
        <Capture version={earlier} node={earlierNode} label="Flagged memory" />
      )}
      <li
        className="lineage-node"
        data-kind="withdrawal"
        data-node={node}
        data-from-withdrawal={atReplacement ? earlierNode : "selected"}
        data-to-withdrawal={atReplacement ? "selected" : undefined}
      >
        <div className="lineage-node-head">
          <div className="lineage-label">
            <FileText size={14} aria-hidden="true" />
            <EvidenceLink
              reference={capturedEvent(notice.source_id, notice.event_id)}
            >
              Change notice
            </EvidenceLink>
          </div>
          {currentFinding !== findingId && (
            <Link
              to="/findings"
              search={{ finding: findingId }}
              className="evidence-link text-xs"
            >
              View Finding
            </Link>
          )}
        </div>
      </li>
      {!atReplacement && (
        <Capture
          version={replacement}
          node={`${node}-replacement`}
          from={node}
          label="Separate memory record"
        />
      )}
    </>
  );
}
