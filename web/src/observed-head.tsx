import { useEffect, useState } from "react";
import { z } from "zod";
import { readJournal } from "./journal-api";

const head = z.object({
  status: z.literal("unknown"),
  reason: z.enum(["no_verified_baseline", "unordered_writes"]),
});

type Head = z.infer<typeof head>;

const explanation = {
  no_verified_baseline:
    "A verified baseline is needed to establish the current state.",
  unordered_writes:
    "The Journal recorded multiple versions. Their native write order is unknown.",
} satisfies Record<Head["reason"], string>;

/** Show what the Journal can establish about the record's current state. */
export function ObservedHead({
  version,
  token,
}: {
  version: string;
  token: string;
}) {
  const [observed, setObserved] = useState<Head>();
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const request = new AbortController();
    readJournal(
      `memory-versions/${encodeURIComponent(version)}/head`,
      token,
      request.signal,
    )
      .then((value) => head.parse(value))
      .then((value) => {
        if (!request.signal.aborted) setObserved(value);
      })
      .catch(() => {
        if (!request.signal.aborted) setFailed(true);
      });
    return () => request.abort();
  }, [token, version]);

  return (
    <section className="entry" aria-labelledby="current-state">
      <h2 id="current-state">Current state</h2>
      {observed ? (
        <>
          <p>
            <strong>Unknown</strong>
          </p>
          <p>{explanation[observed.reason]}</p>
        </>
      ) : failed ? (
        <p role="alert">Current state is unavailable.</p>
      ) : (
        <p role="status">Loading current state…</p>
      )}
    </section>
  );
}
