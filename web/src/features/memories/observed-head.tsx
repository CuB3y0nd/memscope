import { useEffect, useState } from "react";
import { z } from "zod";
import type { JournalReader } from "../../journal/client";
import { EventLink } from "../../ui/evidence-links";

const event = z.object({ source_id: z.string(), event_id: z.string() });
const snapshot = z.object({
  event,
  captured_at: z.string(),
});

const head = z.discriminatedUnion("status", [
  z.object({ status: z.literal("known_at_snapshot"), snapshot }),
  z.object({
    status: z.literal("unknown"),
    reason: z.enum([
      "no_verified_baseline",
      "unordered_writes",
      "unverified_after_snapshot",
    ]),
    deletion: event.optional(),
    snapshot: snapshot.optional(),
  }),
]);

type Head = z.infer<typeof head>;

const explanation = {
  no_verified_baseline:
    "The Journal has no verified current snapshot for this record.",
  unordered_writes:
    "The Journal recorded multiple versions. Their native write order is unknown.",
  unverified_after_snapshot:
    "The Journal received later evidence that may affect this record.",
} satisfies Record<Extract<Head, { status: "unknown" }>["reason"], string>;

/**
 * Fetch state evidence for the native record behind one immutable version.
 *
 * A verified snapshot includes its original capture link. When the Journal
 * reports uncertainty, show its reason and any retained snapshot or deletion
 * evidence. Fetch failures have their own status.
 */
export function ObservedHead({
  version,
  read,
}: {
  version: string;
  read: JournalReader;
}) {
  const [observed, setObserved] = useState<Head>();
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const request = new AbortController();
    read(`memory-versions/${encodeURIComponent(version)}/head`, request.signal)
      .then((value) => head.parse(value))
      .then((value) => {
        if (!request.signal.aborted) setObserved(value);
      })
      .catch(() => {
        if (!request.signal.aborted) setFailed(true);
      });
    return () => {
      request.abort();
    };
  }, [read, version]);

  return (
    <section className="entry" aria-labelledby="current-state">
      <h2 id="current-state">Current state</h2>
      {observed ? (
        <>
          {observed.status === "known_at_snapshot" ? (
            <p className="font-semibold">Known at snapshot</p>
          ) : (
            <>
              <p className="font-semibold text-[#78531c]">Unknown</p>
              <p>{explanation[observed.reason]}</p>
            </>
          )}
          {observed.snapshot && (
            <>
              <p>
                Verified at <time>{observed.snapshot.captured_at}</time>
              </p>
              <EventLink
                source={observed.snapshot.event.source_id}
                id={observed.snapshot.event.event_id}
              >
                View verified snapshot
              </EventLink>
            </>
          )}
          {observed.status === "unknown" && observed.deletion && (
            <EventLink
              source={observed.deletion.source_id}
              id={observed.deletion.event_id}
            >
              View recorded deletion
            </EventLink>
          )}
        </>
      ) : failed ? (
        <p role="alert">Current state is unavailable.</p>
      ) : (
        <p role="status">Loading current state…</p>
      )}
    </section>
  );
}
