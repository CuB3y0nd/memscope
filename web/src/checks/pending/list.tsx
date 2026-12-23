import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { EvidenceLink } from "../../evidence/links";
import type {
  EventRef,
  CheckApproval,
  PendingCheck,
} from "../../journal/evidence/check";
import { capturedEvent } from "../../journal/evidence/references";
import { Loading, ReadError } from "../../ui/status";
import { checkLabel } from "../approval";
import { QueuedCheckSheet } from "../run/selection";
import { checksFor, useReviewQueue } from "./queue";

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
  showEmpty = false,
  recording,
}: {
  approvals: CheckApproval[];
  showEmpty?: boolean;
  recording: EventRef | undefined;
}) {
  const [selected, setSelected] = useState<PendingCheck>();
  const work = useReviewQueue(true, true);
  if (work.isPending)
    return showEmpty ? <Loading>Reading outstanding checks…</Loading> : null;
  if (work.isError) return <ReadError error={work.error} />;
  const { truncated } = work.data;
  const items = recording
    ? checksFor(work.data.items, recording)
    : work.data.items;
  function approval(item: PendingCheck) {
    return approvals.find(
      ({ check, source_id }) =>
        check.id === item.check.id &&
        check.revision === item.check.revision &&
        source_id === item.subject.source_id,
    );
  }
  const current = selected && approval(selected);
  const active = items.flatMap((item) => {
    const binding = approval(item);
    return binding ? [{ item, binding }] : [];
  });
  if (!active.length && !current && !showEmpty) return null;
  const pending = items.filter((item) => item.check_id === null).length;
  return (
    <>
      <section
        className="surface check-queue"
        aria-labelledby="check-queue-title"
      >
        <header className="section-head">
          <h2 id="check-queue-title">
            {recording ? "Checks for this recording" : "Outstanding checks"}
          </h2>
          <p>
            {truncated ? (
              recording ? (
                "From the first 50 checks"
              ) : (
                "First 50 shown"
              )
            ) : (
              <>
                {pending} pending · {items.length - pending} inconclusive
              </>
            )}
          </p>
        </header>
        <div className="section-body detail-stack">
          {recording && (
            <Link
              className="evidence-link text-sm"
              to="/checks"
              search={{ queue: true }}
            >
              All outstanding checks
            </Link>
          )}
          {active.length === 0 && (
            <p className="text-muted">No outstanding checks in this view.</p>
          )}
          <ul
            className="max-h-96 divide-y divide-rule overflow-y-auto"
            aria-label="Outstanding checks"
          >
            {active.map(({ item, binding }) => (
              <li
                key={JSON.stringify([item.check, item.subject])}
                className="grid gap-2 py-2 first:pt-0 last:pb-0"
              >
                <div className="min-w-0">
                  <h3 className="wrap-anywhere">{checkLabel(binding.name)}</h3>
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
                    Inspect evidence
                  </button>
                </div>
              </li>
            ))}
          </ul>
          {truncated && (
            <p className="text-sm text-muted">
              Showing the oldest pending work first. Open Settings for totals
              across all approved checks.
            </p>
          )}
        </div>
      </section>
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
