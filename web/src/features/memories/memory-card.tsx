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
      <div className="entry-heading">
        <strong>Observed memory</strong>
        <span className="source">{item.source_id}</span>
      </div>
      <p className="memory-text">{item.text}</p>
      <dl className="evidence">
        <div>
          <dt>Version</dt>
          <dd>
            {detail ? (
              <code>{item.version_id}</code>
            ) : (
              <VersionLink id={item.version_id}>
                Open version <code>{item.version_id}</code>
              </VersionLink>
            )}
          </dd>
        </div>
        <div>
          <dt>Native ID</dt>
          <dd>
            <code>{item.native_id}</code>
          </dd>
        </div>
        <div>
          <dt>Captured by</dt>
          <dd>
            <EventLink source={item.source_id} id={item.captured_by}>
              Open write event
            </EventLink>
          </dd>
        </div>
        {detail && (
          <>
            <div>
              <dt>Native creation time</dt>
              <dd>{item.native_times?.created_at ?? "Unknown"}</dd>
            </div>
            <div>
              <dt>Native modification time</dt>
              <dd>{item.native_times?.updated_at ?? "Unknown"}</dd>
            </div>
          </>
        )}
      </dl>
    </article>
  );
}
