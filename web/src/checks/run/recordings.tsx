import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { eventPreview, eventTitle } from "../../evidence/activity/event-title";
import { ReceiptTime } from "../../evidence/activity/receipt-time";
import { readJournal } from "../../journal/client";
import type { CheckApproval, EventRef } from "../../journal/evidence/check";
import { eventPage, type Event } from "../../journal/evidence/event";
import { Loading, ReadError } from "../../ui/status";
import { recordingNames } from "../registered/profiles";

/** Only offer recordings of the requested source and kind. Core verifies each selection. */
export function matchesRecording(
  event: Event,
  source: string,
  kind: CheckApproval["subject_kind"],
) {
  const payload = event.observation.payload;
  return (
    event.source_id === source &&
    payload.kind === kind &&
    (payload.kind !== "mutation" || payload.change === "write") &&
    (payload.kind !== "state_observed" || payload.members !== undefined)
  );
}

/** Page through authorized observations without assuming the latest page holds a match. */
export function RecordingPicker({
  source,
  kind,
  selected,
  select,
}: {
  source: string;
  kind: CheckApproval["subject_kind"];
  selected: EventRef | undefined;
  select: (event: EventRef | undefined) => boolean;
}) {
  const [cursor, setCursor] = useState<string>();
  const page = useQuery({
    queryKey: ["check-recordings", cursor],
    queryFn: ({ signal }) => {
      const args = new URLSearchParams({ include_runs: "true", limit: "25" });
      if (cursor) args.set("after", cursor);
      return readJournal(`events?${args.toString()}`, eventPage, signal);
    },
  });
  const choices = page.isSuccess
    ? page.data.events.filter((event) => matchesRecording(event, source, kind))
    : [];
  const next = page.isSuccess ? page.data.next_cursor : null;

  function changePage(after?: string) {
    if (select(undefined)) setCursor(after);
  }
  return (
    <fieldset className="detail-stack">
      <legend className="mb-2 font-medium">Choose a recording</legend>
      {page.isPending && <Loading>Reading recordings…</Loading>}
      {page.isError && <ReadError error={page.error} />}
      {page.isSuccess && choices.length === 0 && (
        <p className="text-muted">
          No matching {recordingNames[kind]} on this page.
        </p>
      )}
      {choices.length > 0 && (
        <ul className="max-h-64 min-w-0 divide-y divide-rule overflow-y-auto rounded-md border border-rule">
          {choices.map(({ observation, received_at }) => (
            <li key={observation.event_id}>
              <label className="flex cursor-pointer items-baseline gap-2 px-3 py-2 hover:bg-canvas has-checked:bg-accent-bg">
                <input
                  type="radio"
                  name="check-recording"
                  className="accent-accent"
                  checked={
                    selected?.event_id === observation.event_id &&
                    selected.source_id === source
                  }
                  onChange={() => {
                    select({
                      source_id: source,
                      event_id: observation.event_id,
                    });
                  }}
                />
                <span className="min-w-0">
                  <span className="text-sm font-medium">
                    {eventTitle(observation.payload)}
                  </span>{" "}
                  <ReceiptTime value={received_at} />
                  <span className="line-clamp-2 wrap-anywhere">
                    {eventPreview(observation.payload)}
                  </span>
                </span>
              </label>
            </li>
          ))}
        </ul>
      )}
      {(cursor || next) && (
        <div className="flex flex-wrap gap-2">
          {cursor && (
            <button
              type="button"
              className="button quiet"
              onClick={() => {
                changePage();
              }}
            >
              Latest recordings
            </button>
          )}
          {next && (
            <button
              type="button"
              className="button"
              onClick={() => {
                changePage(next);
              }}
            >
              Older recordings
            </button>
          )}
        </div>
      )}
    </fieldset>
  );
}
