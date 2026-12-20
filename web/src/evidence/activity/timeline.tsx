import type { ReviewPage } from "../../checks/pending/queue";
import { ReviewLink } from "../../checks/pending/link";
import { skipToken, useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { readJournal } from "../../journal/client";
import {
  journalEvent,
  type Event,
  eventPage,
} from "../../journal/evidence/event";
import {
  capturedEvent,
  referencePath,
} from "../../journal/evidence/references";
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
  focus,
}: {
  queue: ReviewPage | undefined;
  registration: CaptureSources | undefined;
  focus: { source: string; id: string } | undefined;
}) {
  const [pages, setPages] = useState<string[]>([]);
  const cursor = pages.at(-1);
  const observationRow = useRef<HTMLTableRowElement>(null);
  const observations = useRef<HTMLHeadingElement>(null);
  const page = useQuery({
    queryKey: ["activity", cursor],
    queryFn: ({ signal }) => {
      const args = new URLSearchParams({ include_runs: "true", limit: "12" });
      if (cursor) args.set("after", cursor);
      return readJournal(`events?${args.toString()}`, eventPage, signal);
    },
  });
  const next = page.isSuccess ? page.data.next_cursor : null;
  const onPage = page.data?.events.find(
    (entry) =>
      entry.source_id === focus?.source &&
      entry.observation.event_id === focus.id,
  );
  const path =
    focus && !onPage && !cursor && page.isSuccess
      ? referencePath(capturedEvent(focus.source, focus.id))
      : undefined;
  const linked = useQuery({
    queryKey: ["event", path],
    queryFn: path
      ? ({ signal }) => readJournal(path, journalEvent, signal)
      : skipToken,
  });
  const pinned = path ? linked.data : undefined;
  const selected = onPage ?? pinned;
  const selectedPosition = selected?.position;
  useEffect(() => {
    const row = observationRow.current;
    if (selectedPosition === undefined || !row) return;
    row.focus({ preventScroll: true });
    row.scrollIntoView({ block: "center" });
  }, [selectedPosition]);
  const snapshots =
    page.data?.events.filter(
      (row) =>
        row !== onPage && row.observation.payload.kind === "state_observed",
    ) ?? [];
  const activity =
    page.data?.events.filter(
      (row) =>
        row.observation.payload.kind !== "state_observed" || row === onPage,
    ) ?? [];
  const visible = pinned ? [pinned, ...activity] : activity;
  const move = (target: string | null) => {
    setPages((history) =>
      target === null ? history.slice(0, -1) : [...history, target],
    );
    observations.current?.focus();
  };
  return (
    <section className="surface activity-panel" aria-label="Recorded activity">
      <ActivityTasks />
      <h3 ref={observations} tabIndex={-1} className="px-4 py-3">
        Observations
      </h3>
      {path && linked.isPending && (
        <Loading>Finding the linked observation…</Loading>
      )}
      {path && linked.isError && <ReadError error={linked.error} />}
      {page.isPending && <Loading>Loading activity…</Loading>}
      {page.isError && <ReadError error={page.error} />}
      {page.isSuccess && (
        <>
          {page.data.events.length === 0 && visible.length === 0 && (
            <Unknown>No observations recorded yet.</Unknown>
          )}
          {visible.length > 0 && (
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
                  {visible.map((event) => {
                    const { payload, event_id: id } = event.observation;
                    const isExtraction =
                      payload.kind === "operation" &&
                      payload.name === "extract";
                    const preview =
                      isExtraction && "text" in payload.inputs.new_messages
                        ? payload.inputs.new_messages.text
                        : eventPreview(payload);
                    const label = previewLabel(payload);
                    const focused = event === selected;
                    return (
                      <tr
                        key={`${event.source_id}/${id}`}
                        ref={focused ? observationRow : undefined}
                        tabIndex={focused ? -1 : undefined}
                        aria-current={focused ? "true" : undefined}
                        className={focused ? "bg-accent-bg" : undefined}
                      >
                        <td>
                          {event === pinned && (
                            <p className="mb-1 text-xs font-medium text-accent">
                              Linked observation
                            </p>
                          )}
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
      {(pages.length > 0 || next !== null) && (
        <nav
          className="section-foot flex flex-wrap items-center gap-3"
          aria-label="Observation pages"
        >
          <button
            className="button"
            type="button"
            disabled={!cursor}
            onClick={() => {
              move(null);
            }}
          >
            Previous page
          </button>
          <span className="text-sm text-muted" role="status">
            Page {pages.length + 1}
          </span>
          <button
            className="button"
            type="button"
            disabled={next === null}
            onClick={() => {
              if (next) move(next);
            }}
          >
            Next page
          </button>
        </nav>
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
