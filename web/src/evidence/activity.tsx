import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { readJournal } from "../journal/client";
import { eventPage, type Event } from "../journal/event";
import { capturedEvent } from "../journal/references";
import { captureRole, type CaptureSources } from "../journal/settings";
import { Loading, ReadError, Unknown } from "../ui/status";
import { EvidenceLink } from "./links";

/** A human-readable label for the actual operation recorded in the Journal. */
export function eventTitle(payload: Event["observation"]["payload"]): string {
  switch (payload.kind) {
    case "operation":
      return "Memory extraction";
    case "mutation":
      return payload.change === "delete" ? "Deletion recorded" : "Memory write";
    case "state_observed":
      return "Verified snapshot";
    case "retrieval":
      return "Native recall";
    case "capture_gap":
      return "Capture gap";
    case "task_started":
      return "Task started";
    case "context_use":
      return "Model context recorded";
    case "task_result":
      return "Task result recorded";
  }
}

/** A bounded window onto real observations, ordered by Journal receipt. */
export function Activity({
  registration,
}: {
  registration: CaptureSources | undefined;
}) {
  const [cursor, setCursor] = useState<string>();
  const page = useQuery({
    queryKey: ["activity", cursor],
    queryFn: ({ signal }) => {
      const args = new URLSearchParams({ include_runs: "true", limit: "12" });
      if (cursor) args.set("after", cursor);
      return readJournal(`events?${args.toString()}`, eventPage, signal);
    },
  });
  return (
    <section className="surface activity-panel" aria-label="Recorded activity">
      <div className="section-head">
        <div>
          <h2>Recorded activity</h2>
          <p>Ordered by Journal receipt</p>
        </div>
        <button
          className="button quiet"
          onClick={() => {
            if (cursor) setCursor(undefined);
            else void page.refetch();
          }}
        >
          {cursor ? "Latest activity" : "Refresh"}
        </button>
      </div>
      {page.isPending && <Loading>Loading activity…</Loading>}
      {page.isError && <ReadError error={page.error} />}
      {page.isSuccess && (
        <>
          {page.data.events.length === 0 && (
            <Unknown>
              The Journal has no recorded activity in this view.
            </Unknown>
          )}
          {page.data.events.length > 0 && (
            <div className="table-scroll">
              <table className="evidence-table">
                <thead>
                  <tr>
                    <th>Observation</th>
                    <th>Source</th>
                    <th>Received at</th>
                  </tr>
                </thead>
                <tbody>
                  {page.data.events.map((event) => (
                    <tr
                      key={`${event.source_id}/${event.observation.event_id}`}
                    >
                      <td>
                        <EvidenceLink
                          reference={capturedEvent(
                            event.source_id,
                            event.observation.event_id,
                          )}
                        >
                          {eventTitle(event.observation.payload)}
                        </EvidenceLink>
                      </td>
                      <td className="text-muted" title={event.source_id}>
                        {captureRole(event.source_id, registration)}
                      </td>
                      <td>
                        <time dateTime={event.received_at}>
                          {new Date(event.received_at).toLocaleString()}
                        </time>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div className="section-foot">
            <span>
              Journal boundary <b className="mono">{page.data.through}</b>
            </span>
            {page.data.next_cursor && (
              <button
                className="button"
                onClick={() => {
                  setCursor(page.data.next_cursor ?? undefined);
                }}
              >
                Older observations
              </button>
            )}
          </div>
        </>
      )}
    </section>
  );
}
