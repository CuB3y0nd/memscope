import { EventLink } from "../../ui/evidence-links";
import { RecallHits } from "../../ui/recall-hits";
import type { RunEvidence } from "./schema";

/** Show scoped native searches and mark the exact verified context slot. */
export function RunRecalls({
  evidence,
  context,
}: {
  evidence: RunEvidence["recalls"];
  context: NonNullable<RunEvidence["context"]>["retrieval"] | undefined;
}) {
  return (
    <section aria-label="Recorded recall" className="entry">
      <h2>Recorded recall</h2>
      {evidence.searches.length === 0 && (
        <p role="status">No recall was recorded for this run.</p>
      )}
      {evidence.searches.length > 1 && (
        <p className="text-sm text-muted">
          {evidence.truncated
            ? "Showing the five most recent searches by Journal receipt. Older searches are available in Timeline."
            : "Searches are ordered by when the Journal received them."}
        </p>
      )}
      {evidence.searches.map((search) => {
        const sentPosition =
          context?.source_id === search.source_id &&
          context.event_id === search.event_id
            ? context.position
            : undefined;
        return (
          <article key={search.event_id} className="border-t border-rule py-2">
            <p className="memory-text">{search.query}</p>
            <RecallHits hits={search.hits} sentPosition={sentPosition} />
            <EventLink source={search.source_id} id={search.event_id}>
              Open original recall
            </EventLink>
          </article>
        );
      })}
    </section>
  );
}
