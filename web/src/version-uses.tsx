import { useEffect, useState } from "react";
import { z } from "zod";
import { readJournal } from "./journal-api";
import { RunLink } from "./links";

const uses = z.array(
  z.object({
    source_id: z.string(),
    run_id: z.string(),
    session_id: z.string(),
    context_event_id: z.string(),
    received_at: z.string(),
  }),
);

type Uses = z.infer<typeof uses>;
type Load = { uses?: Uses; error?: string };

/** Show the model requests verified to use this exact historical version. */
export function VersionUses({ id, token }: { id: string; token: string }) {
  const [load, setLoad] = useState<Load>({});
  useEffect(() => {
    const controller = new AbortController();
    readJournal(
      `memory-versions/${encodeURIComponent(id)}/uses`,
      token,
      controller.signal,
    )
      .then((value) => uses.parse(value))
      .then((records) => {
        if (!controller.signal.aborted) setLoad({ uses: records });
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setLoad({
            error:
              error instanceof Error
                ? error.message
                : "Could not read recorded uses.",
          });
        }
      });
    return () => controller.abort();
  }, [id, token]);

  return (
    <section className="entry" aria-labelledby="recorded-uses">
      <h2 id="recorded-uses">Recorded uses</h2>
      {load.error && (
        <p role="alert" className="error">
          {load.error}
        </p>
      )}
      {!load.error && !load.uses && <p role="status">Loading recorded uses…</p>}
      {load.uses?.length === 0 && (
        <p>No verified uses recorded for this version.</p>
      )}
      {load.uses && load.uses.length > 0 && (
        <ul className="version-uses">
          {load.uses.map((use) => (
            <li key={use.context_event_id}>
              <div className="entry-heading">
                <RunLink source={use.source_id} id={use.run_id}>
                  Open Run Inspector <code>{use.run_id}</code>
                </RunLink>
                <time className="sequence">{use.received_at} UTC</time>
              </div>
              <span className="session">{use.session_id}</span>
            </li>
          ))}
        </ul>
      )}
      {load.uses?.length === 100 && (
        <p>Showing the 100 most recent recorded uses.</p>
      )}
    </section>
  );
}
