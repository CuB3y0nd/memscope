import type { JournalReader } from "../../journal/client";
import { useJournalPages, type JournalPage } from "../../journal/use-pages";
import { EventCard } from "./event-card";
import { parseEventPage, timelinePath, type Event } from "./schema";

/** Show a Timeline whose continuation stays within the initial Journal boundary. */
export function TimelineFeed({
  initial,
  read,
}: {
  initial: JournalPage<Event>;
  read: JournalReader;
}) {
  const page = useJournalPages({
    path: timelinePath,
    read,
    parse: parseEventPage,
    initial,
  });
  return (
    <>
      {page.items.map((item) => (
        <EventCard key={item.position} item={item} detail={false} />
      ))}
      {!page.pending && !page.error && page.items.length === 0 && (
        <p className="text-muted">
          No evidence recorded yet. Connect a Target to record evidence.
        </p>
      )}
      {page.pending && <p role="status">Loading Timeline events…</p>}
      {page.error && (
        <>
          <p className="text-[#953e27]" role="alert">
            {page.error}
          </p>
          <button className="justify-self-start" onClick={page.restart}>
            Restart Timeline
          </button>
        </>
      )}
      {!page.error && page.nextCursor && (
        <button
          className="justify-self-start"
          disabled={page.pending}
          onClick={page.loadOlder}
        >
          Load older events
        </button>
      )}
    </>
  );
}
