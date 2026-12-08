import { EventLink, VersionLink } from "../../ui/evidence-links";
import type { Version } from "./schema";

/** Display the immutable text and capture reference for a memory. */
export function MemoryCard({
  item,
  detail,
}: {
  item: Version;
  detail: boolean;
}) {
  return (
    <article className="entry">
      {detail && <h2>Recorded memory</h2>}
      <p className="memory-text">{item.text}</p>
      {detail ? (
        <>
          <EventLink source={item.source_id} id={item.captured_by}>
            View write
          </EventLink>
          {item.native_times && (
            <dl className="mt-3 flex flex-wrap gap-x-6 gap-y-2">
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
          <details className="mt-4 border-t border-rule pt-2 text-sm text-muted">
            <summary className="cursor-pointer">Memory details</summary>
            <dl className="mt-2 space-y-1 wrap-anywhere">
              <div>
                <dt>Source</dt>
                <dd>{item.source_id}</dd>
              </div>
              <div>
                <dt>Version</dt>
                <dd>{item.version_id}</dd>
              </div>
              <div>
                <dt>Native ID</dt>
                <dd>{item.native_id}</dd>
              </div>
            </dl>
          </details>
        </>
      ) : (
        <VersionLink id={item.version_id}>View memory</VersionLink>
      )}
    </article>
  );
}
