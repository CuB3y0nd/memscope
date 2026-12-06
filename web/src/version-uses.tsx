import { z } from "zod";
import { RunLink } from "./links";
import { useJournalPages } from "./use-journal-pages";

const memoryUse = z.object({
  source_id: z.string(),
  run_id: z.string(),
  session_id: z.string(),
  context_event_id: z.string(),
  received_at: z.string(),
});

const usePage = z.object({
  uses: z.array(memoryUse),
  through: z.string().regex(/^(0|[1-9][0-9]*)$/),
  next_cursor: z.string().nullable(),
});

function parseUses(value: unknown) {
  const page = usePage.parse(value);
  return { items: page.uses, nextCursor: page.next_cursor };
}

/** Show model requests verified to use this exact historical version. */
export function VersionUses({ id, token }: { id: string; token: string }) {
  const load = useJournalPages({
    path: `memory-versions/${encodeURIComponent(id)}/uses/page`,
    token,
    parse: parseUses,
  });
  return (
    <section className="entry" aria-labelledby="recorded-uses">
      <h2 id="recorded-uses">Recorded uses</h2>
      {load.pending && <p role="status">Loading recorded uses…</p>}
      {load.error && (
        <>
          <p role="alert" className="error">
            {load.error}
          </p>
          <button onClick={load.restart}>Restart recorded uses</button>
        </>
      )}
      {!load.pending && !load.error && load.items.length === 0 && (
        <p>No verified uses recorded for this version.</p>
      )}
      {load.items.length > 0 && (
        <ul className="version-uses">
          {load.items.map((use) => (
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
      {!load.error && load.nextCursor && (
        <button
          className="uses-pagination"
          disabled={load.pending}
          onClick={load.loadOlder}
        >
          Load older uses
        </button>
      )}
    </section>
  );
}
