import { z } from "zod";
import { EventLink, RunLink } from "../../ui/evidence-links";
import type { JournalReader } from "../../journal/client";
import { journalPosition } from "../../journal/schema";
import { useJournalPages } from "../../journal/use-pages";

const memoryUse = z.object({
  source_id: z.string(),
  run_id: z.string(),
  session_id: z.string(),
  context_event_id: z.string(),
  position: journalPosition,
  received_at: z.string(),
});

const usePage = z.object({
  uses: z.array(memoryUse),
  through: journalPosition,
  next_cursor: z.string().nullable(),
});

function parseUses(value: unknown) {
  const page = usePage.parse(value);
  return {
    items: page.uses,
    through: page.through,
    nextCursor: page.next_cursor,
  };
}

/** Show model requests verified to use this exact historical version. */
export function VersionUses({ id, read }: { id: string; read: JournalReader }) {
  const load = useJournalPages({
    path: `memory-versions/${encodeURIComponent(id)}/uses/page`,
    read,
    parse: parseUses,
  });
  return (
    <section className="entry" aria-labelledby="recorded-uses">
      <h2 id="recorded-uses">Recorded uses</h2>
      {load.pending && <p role="status">Loading recorded uses…</p>}
      {load.error && (
        <>
          <p role="alert" className="text-[#953e27]">
            {load.error}
          </p>
          <button onClick={load.restart}>Restart recorded uses</button>
        </>
      )}
      {!load.pending && !load.error && load.items.length === 0 && (
        <p>No verified uses recorded for this version.</p>
      )}
      {load.items.length > 0 && (
        <ul className="divide-y divide-rule [&>li+li]:mt-3 [&>li+li]:pt-3">
          {load.items.map((use) => (
            <li key={use.context_event_id}>
              <div className="entry-heading">
                <RunLink source={use.source_id} id={use.run_id}>
                  Open Run Inspector <code>{use.run_id}</code>
                </RunLink>
                <span className="sequence">
                  <EventLink source={use.source_id} id={use.context_event_id}>
                    Context event #{use.position}
                  </EventLink>
                  <time>Received {use.received_at} UTC</time>
                </span>
              </div>
              <span className="session">{use.session_id}</span>
            </li>
          ))}
        </ul>
      )}
      {!load.error && load.nextCursor && (
        <button
          className="mt-3"
          disabled={load.pending}
          onClick={load.loadOlder}
        >
          Load older uses
        </button>
      )}
    </section>
  );
}
