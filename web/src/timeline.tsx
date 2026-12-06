import { z } from "zod";
import { EventLink, RunLink, VersionLink } from "./links";
import { decision } from "./run-inspector";
import { useJournalPages, type JournalPage } from "./use-journal-pages";

const payload = z.discriminatedUnion("kind", [
  z.object({
    kind: z.literal("mutation"),
    native_id: z.string(),
    text: z.string(),
  }),
  z.object({
    kind: z.literal("retrieval"),
    query: z.string(),
    hits: z.array(
      z.object({
        native_id: z.string(),
        text: z.string(),
      }),
    ),
  }),
  z.object({ kind: z.literal("capture_gap"), dropped: z.number() }),
  z.object({ kind: z.literal("context_use"), run_id: z.string() }),
  z.object({
    kind: z.literal("task_result"),
    run_id: z.string(),
    model: z.string(),
    decision,
  }),
]);
const event = z.object({
  source_id: z.string(),
  position: z.string(),
  received_at: z.string(),
  observation: z.object({
    event_id: z.string(),
    session_id: z.string().nullable(),
    payload,
  }),
  recall_versions: z.array(z.string().nullable()),
});

export type Event = z.infer<typeof event>;

const eventPage = z.object({
  events: z.array(event),
  through: z.string().regex(/^(0|[1-9][0-9]*)$/),
  next_cursor: z.string().nullable(),
});

/** Read the page format returned by the Timeline query. */
export function parseEventPage(value: unknown): JournalPage<Event> {
  const page = eventPage.parse(value);
  return { items: page.events, nextCursor: page.next_cursor };
}

/** Read the exact event format used by historical links. */
export function parseEvent(value: unknown): Event {
  return event.parse(value);
}

export const timelinePath = "events/page?include_runs=true";

function Session({ value }: { value: string | null }) {
  return value && <span className="session">{value}</span>;
}

export function EventCard({ item, detail }: { item: Event; detail: boolean }) {
  const { payload, event_id: id, session_id: session } = item.observation;
  const label = {
    mutation: "Memory written",
    retrieval: "Memory recalled",
    capture_gap: "Capture gap",
    context_use: "Model context recorded",
    task_result: "Support decision recorded",
  }[payload.kind];
  return (
    <article className={`entry ${payload.kind === "capture_gap" ? "gap" : ""}`}>
      <div className="entry-heading">
        <strong>
          {"run_id" in payload ? (
            <RunLink source={item.source_id} id={payload.run_id}>
              {label}
            </RunLink>
          ) : detail ? (
            label
          ) : (
            <EventLink source={item.source_id} id={id}>
              {label}
            </EventLink>
          )}
        </strong>
        <span className="sequence">
          #{item.position} <time>{item.received_at} UTC</time>
        </span>
      </div>
      <Session value={session} />
      {payload.kind === "mutation" && (
        <>
          <p className="memory-text">{payload.text}</p>
          <VersionLink id={id}>Open observed version</VersionLink>
        </>
      )}
      {payload.kind === "retrieval" && (
        <>
          <p className="memory-text">{payload.query}</p>
          <ol className="hits">
            {payload.hits.map((hit, index) => {
              const linked = item.recall_versions[index];
              return (
                <li key={index}>
                  <div>{hit.text}</div>
                  {linked ? (
                    <VersionLink id={linked}>Open observed version</VersionLink>
                  ) : (
                    <small>Original version unverified</small>
                  )}
                </li>
              );
            })}
          </ol>
          {payload.hits.length === 0 && <p>No memories returned.</p>}
        </>
      )}
      {payload.kind === "capture_gap" && (
        <p>{payload.dropped} observation(s) could not be delivered.</p>
      )}
    </article>
  );
}

/** Show a Timeline whose continuation stays within the initial Journal boundary. */
export function TimelineFeed({
  initial,
  token,
}: {
  initial: JournalPage<Event>;
  token: string;
}) {
  const page = useJournalPages({
    path: timelinePath,
    token,
    parse: parseEventPage,
    initial,
  });
  return (
    <>
      {page.items.map((item) => (
        <EventCard key={item.position} item={item} detail={false} />
      ))}
      {!page.pending && !page.error && page.items.length === 0 && (
        <p className="empty">
          No evidence recorded yet. Run the support example, then refresh.
        </p>
      )}
      {page.pending && <p role="status">Loading Timeline events…</p>}
      {page.error && (
        <>
          <p className="error" role="alert">
            {page.error}
          </p>
          <button className="timeline-pagination" onClick={page.restart}>
            Restart Timeline
          </button>
        </>
      )}
      {!page.error && page.nextCursor && (
        <button
          className="timeline-pagination"
          disabled={page.pending}
          onClick={page.loadOlder}
        >
          Load older events
        </button>
      )}
    </>
  );
}
