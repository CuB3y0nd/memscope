import { useEffect, useState } from "react";
import { JournalNotFoundError } from "../journal/client";
import {
  readContentPart,
  type ContentScope,
  type ContentSummary,
} from "../journal/content";

type Part =
  { status: "available"; text: string } | { status: "missing" | "failed" };

/** Expand a recorded field and load its original text one bounded part at a time. */
export function ObservedContent({
  scope,
  summary,
  label,
}: {
  scope: ContentScope;
  summary: ContentSummary;
  label: string;
}) {
  const [open, setOpen] = useState(false);
  return (
    <details
      onToggle={(event) => {
        setOpen(event.currentTarget.open);
      }}
      className="my-2 overflow-hidden rounded border border-rule bg-canvas"
    >
      <summary className="cursor-pointer px-3 py-2 text-sm font-semibold text-link focus-visible:outline-2 focus-visible:outline-link">
        {label}
        {summary.status === "partial" && (
          <span className="ms-2 font-normal text-amber-800">
            Capture incomplete
          </span>
        )}
      </summary>
      {open && <ContentParts scope={scope} summary={summary} />}
    </details>
  );
}

function ContentParts({
  scope: { event, read, source },
  summary: { field, chunks, received, status },
}: {
  scope: ContentScope;
  summary: ContentSummary;
}) {
  const [index, setIndex] = useState(0);
  const [revision, setRevision] = useState(0);
  const [load, setLoad] = useState<{
    index: number;
    revision: number;
    part: Part;
  }>();
  const part =
    load?.index === index && load.revision === revision ? load.part : undefined;

  useEffect(() => {
    const controller = new AbortController();
    readContentPart({ event, read, source }, field, index, controller.signal)
      .then((text) => {
        if (!controller.signal.aborted)
          setLoad({ index, revision, part: { status: "available", text } });
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted)
          setLoad({
            index,
            revision,
            part: {
              status:
                error instanceof JournalNotFoundError ? "missing" : "failed",
            },
          });
      });
    return () => {
      controller.abort();
    };
  }, [event, field, index, read, revision, source]);

  return (
    <div className="space-y-2 border-t border-rule px-3 py-2 text-sm">
      {status === "partial" && (
        <p className="text-amber-800">
          Received {received} of {chunks} parts.
        </p>
      )}
      {chunks > 1 && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-muted" aria-live="polite">
            Part {index + 1} of {chunks}
          </span>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={index === 0}
              onClick={() => {
                setIndex(index - 1);
              }}
            >
              Previous part
            </button>
            <button
              type="button"
              disabled={index + 1 === chunks}
              onClick={() => {
                setIndex(index + 1);
              }}
            >
              Next part
            </button>
          </div>
        </div>
      )}
      {!part && <p role="status">Loading recorded content…</p>}
      {part?.status === "available" && (
        <pre
          aria-label="Recorded content"
          className="max-h-80 overflow-auto whitespace-pre-wrap wrap-anywhere rounded border border-rule bg-white px-3 py-2 font-mono text-sm"
          tabIndex={0}
        >
          <code>{part.text}</code>
        </pre>
      )}
      {part?.status === "missing" && (
        <p role="status">
          {status === "partial"
            ? "This part has not been received."
            : "This part is no longer available."}
        </p>
      )}
      {part?.status === "failed" && (
        <p role="alert">The Journal could not load this part.</p>
      )}
      {(part?.status === "failed" || part?.status === "missing") && (
        <button
          type="button"
          onClick={() => {
            setRevision(revision + 1);
          }}
        >
          Retry
        </button>
      )}
    </div>
  );
}
