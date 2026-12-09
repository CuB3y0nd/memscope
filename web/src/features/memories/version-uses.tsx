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

/**
 * List submitted model contexts verified to include this exact version.
 *
 * Page with the same Journal boundary and link each use to its original
 * context and run. Inclusion in context is the evidence available here.
 */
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
                  View run
                </RunLink>
                <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
                  <EventLink source={use.source_id} id={use.context_event_id}>
                    View context
                  </EventLink>
                  <time className="text-sm text-muted">
                    {use.received_at} UTC
                  </time>
                </div>
              </div>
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
