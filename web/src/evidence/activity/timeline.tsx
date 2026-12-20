import type { ReviewPage } from "../../checks/pending/queue";
import { ReviewLink } from "../../checks/pending/link";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { readJournal } from "../../journal/client";
import { type Event, eventPage } from "../../journal/evidence/event";
import { capturedEvent } from "../../journal/evidence/references";
import { captureRole, type CaptureSources } from "../../journal/settings";
import { Loading, ReadError, Unknown } from "../../ui/status";
import { eventPreview, eventTitle } from "./event-title";
import { ActivityTasks } from "./tasks";
import { ReceiptTime } from "./receipt-time";
import { EvidenceLink } from "../links";

/** A bounded window onto real observations, ordered by Journal receipt. */
export function Activity({
  queue,
  registration,
}: {
  queue: ReviewPage | undefined;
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
  const next = page.isSuccess ? page.data.next_cursor : null;
  const snapshots =
    page.data?.events.filter(
      ({ observation }) => observation.payload.kind === "state_observed",
    ) ?? [];
  const activity =
    page.data?.events.filter(
      ({ observation }) => observation.payload.kind !== "state_observed",
    ) ?? [];
  return (
    <section className="surface activity-panel" aria-label="Recorded activity">
      {page.isPending && <Loading>Loading activity…</Loading>}
      {page.isError && <ReadError error={page.error} />}
      {page.isSuccess && (
        <>
          <ActivityTasks
            events={page.data.events}
            through={page.data.through}
          />
          {page.data.events.length === 0 && (
            <Unknown>No observations recorded yet.</Unknown>
          )}
          {activity.length > 0 && (
            <div className="table-scroll">
              <table className="evidence-table">
                <thead>
                  <tr>
                    <th>Observation</th>
                    <th>Captured by</th>
                    <th>Received at</th>
                  </tr>
                </thead>
                <tbody>
                  {activity.map((event) => {
                    const { payload, event_id: id } = event.observation;
                    const isExtraction =
                      payload.kind === "operation" &&
                      payload.name === "extract";
                    const preview =
                      isExtraction && "text" in payload.inputs.new_messages
                        ? payload.inputs.new_messages.text
                        : eventPreview(payload);
                    const label = previewLabel(payload);
                    return (
                      <tr key={`${event.source_id}/${id}`}>
                        <td>
                          <EvidenceLink
                            reference={capturedEvent(event.source_id, id)}
                          >
                            {eventTitle(payload)}
                          </EvidenceLink>
                          {preview && (
                            <div className="detail-stack mt-1">
                              {label && (
                                <p className="text-xs font-medium text-muted">
                                  {label}
                                </p>
                              )}
                              <p className="line-clamp-2 max-w-[48ch] wrap-anywhere text-muted">
                                {preview}
                              </p>
                            </div>
                          )}
                          <ReviewLink
                            page={queue}
                            subject={{
                              source_id: event.source_id,
                              event_id: id,
                            }}
                          />
                        </td>
                        <td className="text-muted" title={event.source_id}>
                          {captureRole(event.source_id, registration)}
                        </td>
                        <td>
                          <ReceiptTime value={event.received_at} />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          {snapshots.length > 0 && (
            <details className="border-t border-rule p-4">
              <summary className="cursor-pointer font-medium">
                Memory state evidence ({snapshots.length})
              </summary>
              <p className="my-2 text-sm text-muted">
                Captured memory state used to verify an experiment or a repair.
              </p>
              <ul className="grid gap-2">
                {snapshots.map(({ source_id, received_at, observation }) => (
                  <li
                    key={`${source_id}/${observation.event_id}`}
                    className="flex flex-wrap gap-x-4"
                  >
                    <EvidenceLink
                      reference={capturedEvent(source_id, observation.event_id)}
                    >
                      Inspect captured state
                    </EvidenceLink>
                    <ReceiptTime value={received_at} />
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
      {(cursor || next) && (
        <div className="section-foot">
          {cursor && (
            <button
              className="button"
              onClick={() => {
                setCursor(undefined);
              }}
            >
              Latest activity
            </button>
          )}
          {next && (
            <button
              className="button"
              onClick={() => {
                setCursor(next);
              }}
            >
              Older observations
            </button>
          )}
        </div>
      )}
    </section>
  );
}

/** Name the displayed text independently of the component that captured it. */
function previewLabel(
  payload: Event["observation"]["payload"],
): string | undefined {
  switch (payload.kind) {
    case "operation":
      return payload.name === "extract" ? "Conversation input" : undefined;
    case "mutation":
      return "Stored memory";
    case "task_started":
      return "Task input";
    case "task_result":
      return "Task output";
    case "retrieval":
      return "Search query";
    default:
      return undefined;
  }
}
