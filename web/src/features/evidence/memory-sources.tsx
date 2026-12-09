import { useEffect, useState } from "react";
import type { JournalReader } from "../../journal/client";
import { EventLink, VersionLink } from "../../ui/evidence-links";
import { memorySourceTrace, type MemorySourceTrace } from "./schema";

type TraceRequest = {
  source: string;
  event: string;
  read: JournalReader;
  atContextEvent?: boolean;
  displayedFragment?: string | null;
};

type TraceLoad =
  { state: "loaded"; trace: MemorySourceTrace } | { state: "failed" };

const stopText: Record<NonNullable<MemorySourceTrace["stop"]>, string> = {
  recall_unverified:
    "The Journal has no verified recall link for this request.",
  version_unverified:
    "The original version for this recall position is unverified.",
  extraction_unavailable:
    "No extraction event is linked to the captured write.",
};

/** Inspect original evidence behind the model request when the investigator opens it. */
export function MemorySources(request: TraceRequest) {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="my-3 rounded border border-rule bg-canvas"
      onToggle={({ currentTarget }) => {
        setOpen(currentTarget.open);
      }}
    >
      <summary className="cursor-pointer px-3 py-2 font-semibold text-link">
        Trace submitted memory
      </summary>
      {open && <TraceEvidence key={request.event} {...request} />}
    </details>
  );
}

function TraceEvidence({
  source,
  event,
  read,
  atContextEvent = false,
  displayedFragment,
}: TraceRequest) {
  const [load, setLoad] = useState<TraceLoad>();
  useEffect(() => {
    const controller = new AbortController();
    const path = `events/${encodeURIComponent(source)}/${encodeURIComponent(event)}/sources`;
    read(path, controller.signal)
      .then((data) => {
        const trace = memorySourceTrace.parse(data);
        if (
          trace.context.source_id !== source ||
          trace.context.event_id !== event
        )
          throw new Error("The Journal returned a different memory trace.");
        if (!controller.signal.aborted) setLoad({ state: "loaded", trace });
      })
      .catch(() => {
        if (!controller.signal.aborted) setLoad({ state: "failed" });
      });
    return () => {
      controller.abort();
    };
  }, [source, event, read]);

  if (!load)
    return (
      <p className="px-3 py-2" role="status">
        Loading memory trace…
      </p>
    );
  if (load.state === "failed") {
    return (
      <p className="px-3 py-2" role="alert">
        The Journal could not load this trace.
      </p>
    );
  }
  const { context, recall, version, write, extraction, stop } = load.trace;
  return (
    <div className="space-y-3 border-t border-rule p-3 text-sm">
      <ol className="space-y-3 border-s-2 border-rule ps-3 empty:hidden">
        {!atContextEvent && (
          <TraceEvent event={context} label="Model request" />
        )}
        {recall && (
          <TraceEvent
            event={recall.event}
            label={`Recall · result ${(recall.position + 1).toString(10)}`}
          />
        )}
        {version && (
          <li>
            <VersionLink id={version.version_id}>
              Original memory version
            </VersionLink>
            {version.text !== displayedFragment && (
              <p className="my-2 max-h-36 overflow-auto whitespace-pre-wrap wrap-anywhere">
                {version.text}
              </p>
            )}
            <dl className="details-grid max-sm:[&>div]:block">
              <div>
                <dt>Created by backend</dt>
                <dd>{version.native_times?.created_at ?? "Unknown"}</dd>
              </div>
              <div>
                <dt>Modified by backend</dt>
                <dd>{version.native_times?.updated_at ?? "Unknown"}</dd>
              </div>
            </dl>
          </li>
        )}
        {write && <TraceEvent event={write} label="Original write" />}
        {extraction && (
          <TraceEvent event={extraction} label="Memory extraction" />
        )}
      </ol>
      {stop && <p role="status">{stopText[stop]}</p>}
    </div>
  );
}

function TraceEvent({
  event,
  label,
}: {
  event: MemorySourceTrace["context"];
  label: string;
}) {
  const receipt = event.received_at.endsWith("Z")
    ? event.received_at
    : `${event.received_at} UTC`;
  return (
    <li>
      <EventLink source={event.source_id} id={event.event_id}>
        {label}
      </EventLink>
      <p className="text-muted">
        Journal received <time>{receipt}</time>
      </p>
    </li>
  );
}
