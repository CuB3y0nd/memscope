import type { RunEvidence } from "../../../journal/evidence/run";
import {
  capturedEvent,
  capturedMemory,
} from "../../../journal/evidence/references";
import { Unknown } from "../../../ui/status";
import { EvidenceLink } from "../../links";
import { RecordedText } from "../content";

type RequestLink = { event: string; number: number };

function slotKey(source: string, event: string, position: number) {
  return JSON.stringify([source, event, position]);
}

/** Index only resolved links from the shown requests, once per request and slot. */
function requestsBySlot(contexts: RunEvidence["contexts"]) {
  const index = new Map<string, RequestLink[]>();
  for (const [position, context] of contexts.entries()) {
    const slots = new Set<string>();
    for (const memory of context.memories) {
      for (const source of memory.sources) {
        if (source) {
          slots.add(
            slotKey(source.source_id, source.event_id, source.position),
          );
        }
      }
    }
    for (const slot of slots) {
      const request = { event: context.event_id, number: position + 1 };
      const recorded = index.get(slot);
      if (recorded) recorded.push(request);
      else index.set(slot, [request]);
    }
  }
  return index;
}

/** Read ordered recall hits alongside their verified links to model requests. */
export function NativeRecall({ run }: { run: RunEvidence }) {
  const requests = requestsBySlot(run.contexts);

  return (
    <section aria-label="Native recall">
      <h4>Native recall</h4>
      {run.recalls.searches.length === 0 && (
        <Unknown>
          No native recall observation is available for this run.
        </Unknown>
      )}
      <div className="detail-stack">
        {run.recalls.searches.map((search) => (
          <div key={search.event_id} className="evidence-group">
            <p className="text-muted">Search query</p>
            <RecordedText text={search.query} />
            {search.hits.length === 0 && (
              <p>The backend returned no matches.</p>
            )}
            <ol className="reference-list">
              {search.hits.map((hit, index) => {
                const linked = requests.get(
                  slotKey(search.source_id, search.event_id, index),
                );
                return (
                  <li key={index}>
                    <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                      <span className="text-muted">Position {index + 1}</span>
                      {linked ? (
                        linked.map((request) => (
                          <EvidenceLink
                            key={request.event}
                            reference={capturedEvent(
                              run.source_id,
                              request.event,
                              run.coverage.through,
                            )}
                          >
                            In model request {request.number}
                          </EvidenceLink>
                        ))
                      ) : (
                        <span className="text-muted">
                          No verified request link
                        </span>
                      )}
                    </div>
                    <p className="wrap-anywhere">{hit.text}</p>
                    {hit.version_id ? (
                      <EvidenceLink reference={capturedMemory(hit.version_id)}>
                        Open observed version
                      </EvidenceLink>
                    ) : (
                      <p className="text-warn">Version unverified.</p>
                    )}
                  </li>
                );
              })}
            </ol>
            <EvidenceLink
              reference={capturedEvent(search.source_id, search.event_id)}
            >
              Open recall event
            </EvidenceLink>
          </div>
        ))}
      </div>
      {run.recalls.truncated && (
        <Unknown>Older native recalls are outside this view.</Unknown>
      )}
    </section>
  );
}
