import type { ReviewPage } from "../../checks/pending/queue";
import { ReviewLink } from "../../checks/pending/link";
import { ChevronLeft, ChevronRight } from "lucide-react";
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
import { Loading, ReadError, Unknown } from "../../ui/status";
import { eventPreview, eventTitle } from "./event-title";
import { ReceiptTime } from "./receipt-time";
import { EvidenceLink } from "../links";
import { ActivityFindingLinks, useActivityFindings } from "./findings";
import { useActivityPageSize } from "./page-size";

/** A bounded window onto real observations, ordered by Journal receipt. */
export function Activity({
  queue,
  focus,
  findingsAvailable,
}: {
  queue: ReviewPage | undefined;
  focus: { source: string; id: string } | undefined;
  findingsAvailable: boolean;
}) {
  const [paging, setPaging] = useState<{ limit: number; cursors: string[] }>();
  const pages = paging?.cursors ?? [];
  const cursor = pages.at(-1);
  const observationItem = useRef<HTMLLIElement>(null);
  const activity = useRef<HTMLElement>(null);
  const size = useActivityPageSize(activity);
  const limit = paging?.limit ?? size;
  const page = useQuery({
    queryKey: ["activity", limit, cursor],
    queryFn:
      limit === undefined
        ? skipToken
        : ({ signal }) => {
            const args = new URLSearchParams({
              include_snapshots: "false",
              limit: String(limit),
            });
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
    const item = observationItem.current;
    if (selectedPosition === undefined || !item) return;
    item.focus({ preventScroll: true });
    item.scrollIntoView({ block: "center" });
  }, [selectedPosition]);
  const observed = page.data?.events ?? [];
  const visible = pinned ? [pinned, ...observed] : observed;
  const findingsFor = useActivityFindings(visible, findingsAvailable);
  const move = (target: string | null) => {
    if (limit === undefined) return;
    const cursors = target === null ? pages.slice(0, -1) : [...pages, target];
    setPaging(cursors.length ? { limit, cursors } : undefined);
    activity.current?.focus({ preventScroll: true });
    window.scrollTo({ top: 0 });
  };
  return (
    <section
      ref={activity}
      tabIndex={-1}
      className="activity-panel"
      aria-label="Recorded activity"
    >
      {path && linked.isError && <ReadError error={linked.error} />}
      {page.isPending && <Loading>Loading activity…</Loading>}
      {page.isError && <ReadError error={page.error} />}
      {page.isSuccess && (
        <>
          {page.data.events.length === 0 && visible.length === 0 && (
            <Unknown>No memory activity recorded yet.</Unknown>
          )}
          {visible.length > 0 && (
            <ol className="activity-list">
              {visible.map((event) => {
                const { payload, event_id: id } = event.observation;
                const isExtraction =
                  payload.kind === "operation" && payload.name === "extract";
                const preview =
                  isExtraction && "text" in payload.inputs.new_messages
                    ? payload.inputs.new_messages.text
                    : eventPreview(payload);
                const label = previewLabel(payload);
                const title = eventTitle(payload);
                const focused = event === selected;
                return (
                  <li
                    key={`${event.source_id}/${id}`}
                    ref={focused ? observationItem : undefined}
                    tabIndex={focused ? -1 : undefined}
                    aria-current={focused ? "true" : undefined}
                  >
                    {event === pinned && (
                      <p className="activity-link-label">Linked observation</p>
                    )}
                    <EvidenceLink
                      reference={capturedEvent(event.source_id, id)}
                      row={{ label: title, description: preview }}
                    >
                      <span className="activity-operation">{title}</span>
                      <span className="activity-receipt">
                        <ReceiptTime value={event.received_at} compact />
                      </span>
                      {preview && (
                        <span className="activity-preview">
                          {label && (
                            <span className="activity-preview-label">
                              {label}
                            </span>
                          )}
                          <span className="record-preview">{preview}</span>
                        </span>
                      )}
                    </EvidenceLink>
                    <div className="activity-actions">
                      <ActivityFindingLinks
                        findings={findingsFor(event.source_id, id)}
                      />
                      <ReviewLink
                        page={queue}
                        subject={{ source_id: event.source_id, event_id: id }}
                      />
                    </div>
                  </li>
                );
              })}
            </ol>
          )}
        </>
      )}
      {(pages.length > 0 || next !== null) && (
        <nav
          className="section-foot activity-pagination"
          aria-label="Observation pages"
        >
          <button
            className="button"
            type="button"
            aria-label="Previous page"
            disabled={!cursor}
            onClick={() => {
              move(null);
            }}
          >
            <ChevronLeft size={16} aria-hidden="true" />
            <span>Previous page</span>
          </button>
          <span className="text-sm text-muted" role="status">
            Page {pages.length + 1}
          </span>
          <button
            className="button"
            type="button"
            aria-label="Next page"
            disabled={next === null}
            onClick={() => {
              if (next) move(next);
            }}
          >
            <span>Next page</span>
            <ChevronRight size={16} aria-hidden="true" />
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
    case "retrieval":
      return "Search query";
    default:
      return undefined;
  }
}
