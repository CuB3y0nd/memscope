import { Fragment, useMemo } from "react";
import { EventLink, VersionLink } from "../../ui/evidence-links";
import type { MemorySearchHit, Version } from "./schema";
import { searchMatchParts, similarMatchParts } from "./search-matches";

/** Display the immutable text and capture reference for a memory. */
export function MemoryCard(
  props:
    | { item: Version; detail: true }
    | {
        item: MemorySearchHit;
        detail: false;
        query?: string | undefined;
        similar: boolean;
      },
) {
  const { item, detail } = props;
  const query = detail ? undefined : props.query;
  const matchParts =
    !detail && props.similar ? similarMatchParts : searchMatchParts;
  const parts = useMemo(
    () => (query ? matchParts(item.text, query) : null),
    [item.text, query, matchParts],
  );
  return (
    <article className="entry">
      {detail && <h2>Recorded memory</h2>}
      <p className="memory-text">
        {parts
          ? parts.map(({ start, text, match }) =>
              match ? (
                <mark key={start} className="rounded-xs bg-amber-200 text-ink">
                  {text}
                </mark>
              ) : (
                <Fragment key={start}>{text}</Fragment>
              ),
            )
          : item.text}
      </p>
      {detail ? (
        <>
          <EventLink source={item.source_id} id={item.captured_by}>
            View capture event
          </EventLink>
          {item.previous_version_id && (
            <p className="mt-2">
              <VersionLink id={item.previous_version_id}>
                View previous version
              </VersionLink>
            </p>
          )}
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
            <dl className="details-grid">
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
