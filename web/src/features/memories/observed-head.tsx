import { useEffect, useState } from "react";
import { z } from "zod";
import type { JournalReader } from "../../journal/client";
import { EventLink } from "../../ui/evidence-links";

const head = z.object({
  status: z.literal("unknown"),
  reason: z.enum(["no_verified_baseline", "unordered_writes"]),
  deletion: z
    .object({ source_id: z.string(), event_id: z.string() })
    .optional(),
});

type Head = z.infer<typeof head>;

const explanation = {
  no_verified_baseline:
    "The Journal has no verified current snapshot for this record.",
  unordered_writes:
    "The Journal recorded multiple versions. Their native write order is unknown.",
} satisfies Record<Head["reason"], string>;

/** Show what the Journal can establish about the record's current state. */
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
          <p>
            <strong className="text-[#78531c]">Unknown</strong>
          </p>
          <p>{explanation[observed.reason]}</p>
          {observed.deletion && (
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
