import { z } from "zod";
import type { JournalReader } from "../../journal/client";
import { journalPosition } from "../../journal/schema";
import { useJournalPages } from "../../journal/use-pages";
import { EventLink, VersionLink } from "../../ui/evidence-links";
import { version } from "./schema";

const historyPage = z.object({
  versions: z.array(version).max(100),
  through: journalPosition,
  next_cursor: z.string().nullable(),
});

/** Validate one fixed-boundary page of observed versions. */
export function parseHistoryPage(value: unknown) {
  const page = historyPage.parse(value);
  return {
    items: page.versions,
    through: page.through,
    nextCursor: page.next_cursor,
  };
}

/** List every retained observation of the selected version's native identity. */
export function VersionHistory({
  id,
  read,
}: {
  id: string;
  read: JournalReader;
}) {
  const load = useJournalPages({
    path: `memory-versions/${encodeURIComponent(id)}/history/page`,
    read,
    parse: parseHistoryPage,
  });
  return (
    <section className="entry" aria-labelledby="observed-history">
      <h2 id="observed-history">Observed history</h2>
      <p className="text-sm text-muted">
        Newest received first. Journal receipt order does not establish native
        update order.
      </p>
      {load.pending && <p role="status">Loading observed history…</p>}
      {load.error && (
        <>
          <p role="alert" className="text-[#953e27]">
            {load.error}
          </p>
          <button onClick={load.restart}>Restart observed history</button>
        </>
      )}
      {!load.pending && !load.error && load.items.length === 0 && (
        <p>No observed versions are available at this Journal boundary.</p>
      )}
      {load.items.length > 0 && (
        <ol className="divide-y divide-rule [&>li+li]:mt-4 [&>li+li]:pt-4">
          {load.items.map((item) => (
            <li key={item.version_id}>
              <div className="entry-heading">
                {item.version_id === id ? (
                  <span className="font-semibold" aria-current="page">
                    Currently open version
                  </span>
                ) : (
                  <VersionLink id={item.version_id}>
                    View historical version
                  </VersionLink>
                )}
                <EventLink source={item.source_id} id={item.captured_by}>
                  View capture
                </EventLink>
              </div>
              <p className="memory-text">{item.text}</p>
              {item.native_times && (
                <dl className="details-grid text-sm">
                  {item.native_times.created_at && (
                    <div>
                      <dt>Native creation time</dt>
                      <dd>{item.native_times.created_at}</dd>
                    </div>
                  )}
                  {item.native_times.updated_at && (
                    <div>
                      <dt>Native modification time</dt>
                      <dd>{item.native_times.updated_at}</dd>
                    </div>
                  )}
                </dl>
              )}
              {item.previous_version_id && (
                <VersionLink id={item.previous_version_id}>
                  View verified previous version
                </VersionLink>
              )}
            </li>
          ))}
        </ol>
      )}
      {!load.error && load.nextCursor && (
        <button
          className="mt-3"
          disabled={load.pending}
          onClick={load.loadOlder}
        >
          Load older versions
        </button>
      )}
      {!load.error && !load.nextCursor && load.items.length > 0 && (
        <p className="mt-3 text-sm text-muted">
          End of observed history at this Journal boundary.
        </p>
      )}
    </section>
  );
}
