import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { EvidenceLink } from "../evidence/links";
import { readJournal } from "../journal/client";
import {
  pendingChecks,
  type CheckApproval,
  type PendingCheck,
} from "../journal/evidence/check";
import { capturedEvent } from "../journal/evidence/references";
import { Loading, ReadError } from "../ui/status";
import { checkLabel } from "./approval";
import { QueuedCheckSheet } from "./run/selection";

function age(seconds: string) {
  const elapsed = BigInt(seconds);
  if (elapsed < 60n) return `${seconds} sec`;
  if (elapsed < 3600n) return `${String(elapsed / 60n)} min`;
  if (elapsed < 86400n) return `${String(elapsed / 3600n)} hr`;
  return `${String(elapsed / 86400n)} d`;
}

/** Reconnect to the exact approval and observation after leaving a review in progress. */
export function PendingChecks({
  approvals,
  expanded,
}: {
  approvals: CheckApproval[];
  expanded: boolean;
}) {
  const [selected, setSelected] = useState<PendingCheck>();
  const work = useQuery({
    queryKey: ["pending-checks"],
    queryFn: ({ signal }) =>
      readJournal("checks/pending", pendingChecks, signal),
    refetchInterval: (query) =>
      query.state.data?.items.length ? 30_000 : false,
  });
  if (work.isPending) return <Loading>Reading outstanding checks…</Loading>;
  if (work.isError) return <ReadError error={work.error} />;
  const { items, truncated } = work.data;
  function approval(item: PendingCheck) {
    return approvals.find(
      ({ check, source_id }) =>
        check.id === item.check.id &&
        check.revision === item.check.revision &&
        source_id === item.subject.source_id,
    );
  }
  const current = selected && approval(selected);
  if (!items.length && !current && !expanded) return null;
  const pending = items.filter((item) => item.check_id === null).length;
  return (
    <>
      <details className="content-field mt-4 bg-surface" open={expanded}>
        <summary>
          Outstanding checks ·{" "}
          {truncated ? (
            "First 50 shown"
          ) : (
            <>
              {pending} pending · {items.length - pending} inconclusive
            </>
          )}
        </summary>
        <div className="content-part detail-stack">
          <p className="text-sm text-muted">
            {items.length === 0
              ? "No checks await review or further evidence."
              : "Pending checks await independent review. Open an inconclusive result to see which evidence is missing."}
          </p>
          <ul
            className="max-h-96 divide-y divide-rule overflow-y-auto"
            aria-label="Outstanding checks"
          >
            {items.map((item) => {
              const binding = approval(item);
              if (!binding) return null;
              return (
                <li
                  key={JSON.stringify([item.check, item.subject])}
                  className="flex flex-wrap items-center justify-between gap-2 py-2"
                >
                  <div className="min-w-0">
                    <h3 className="wrap-anywhere">
                      {checkLabel(binding.name)}
                    </h3>
                    <p className="text-sm text-muted">
                      {item.check_id ? "Inconclusive" : "Pending"} ·{" "}
                      {age(item.age_seconds)} ago
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-3">
                    <EvidenceLink
                      reference={capturedEvent(
                        item.subject.source_id,
                        item.subject.event_id,
                        item.through,
                      )}
                    >
                      Open recording
                    </EvidenceLink>
                    {item.check_id && (
                      <EvidenceLink
                        reference={{ kind: "check", id: item.check_id }}
                      >
                        See gaps
                      </EvidenceLink>
                    )}
                    <button
                      type="button"
                      className="button"
                      onClick={() => {
                        setSelected(item);
                      }}
                    >
                      Review evidence
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>
          {truncated && (
            <p className="text-sm text-muted">
              Showing the oldest pending work first. Open Setup for totals
              across all approved checks.
            </p>
          )}
        </div>
      </details>
      {selected && current && (
        <QueuedCheckSheet
          check={current}
          subject={selected.subject}
          close={() => {
            setSelected(undefined);
          }}
        />
      )}
    </>
  );
}
