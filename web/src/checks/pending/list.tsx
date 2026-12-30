import { useState } from "react";
import { EvidenceLink } from "../../evidence/links";
import type {
  EventRef,
  CheckApproval,
  PendingCheck,
} from "../../journal/evidence/check";
import { capturedEvent } from "../../journal/evidence/references";
import { Loading, ReadError } from "../../ui/status";
import { QueuedCheckSheet } from "../run/selection";
import { checksFor, useReviewQueue } from "./queue";
import { ReviewSubject } from "./subject";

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
  recording,
}: {
  approvals: CheckApproval[];
  recording: EventRef | undefined;
}) {
  const [selected, setSelected] = useState<PendingCheck>();
  const work = useReviewQueue(true, true);
  if (work.isPending) return <Loading>Reading outstanding checks…</Loading>;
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
  const pending = items.filter((item) => item.check_id === null).length;
  return (
    <>
      <section className="surface" aria-labelledby="check-queue-title">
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
        {active.length === 0 ? (
          <p className="section-body text-muted">
            No outstanding checks in this view.
          </p>
        ) : (
          <ul className="divide-y divide-rule" aria-label="Outstanding checks">
            {active.map(({ item, binding }) => (
              <li
                key={
                  item.job_id ??
                  item.check_id ??
                  JSON.stringify([item.check, item.subject, item.through])
                }
                className="section-body grid gap-2"
              >
                <ReviewSubject
                  item={item}
                  name={binding.name}
                  elapsed={age(item.age_seconds)}
                />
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
                      Open check result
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
        )}
      </section>
      {selected && current && (
        <QueuedCheckSheet
          check={current}
          subject={selected.subject}
          job={selected.job_id ?? undefined}
          close={() => {
            setSelected(undefined);
          }}
        />
      )}
    </>
  );
}
