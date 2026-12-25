import { DetailDialog } from "../../ui/detail-dialog";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import {
  readContentPart,
  type ContentSummary,
} from "../../journal/evidence/content";
import type { CapturedText } from "../../journal/evidence/schema";
import { Loading, ReadError, Unknown } from "../../ui/status";
import { RecordViewer } from "./record-viewer";

/** Keep a routing alias distinct from the identity of the serving model. */
export function RequestedModel({ name }: { name: string | null | undefined }) {
  if (!name) return null;
  return (
    <p className="text-muted wrap-anywhere">
      Requested model <code>{name}</code>
    </p>
  );
}

/** Recorded evidence formatted as literal text, never evaluated as markup. */
export function RecordedText({ text }: { text: string | undefined | null }) {
  if (text === null) return <Unknown>Content is unavailable.</Unknown>;
  if (text === undefined) return <Unknown>Content was not observed.</Unknown>;
  if (!text) return <p className="text-muted">Empty.</p>;
  let value: unknown;
  if (/^\s*[[{]/u.test(text)) {
    try {
      value = JSON.parse(text);
    } catch {
      // A captured preview or one content part can end inside a value.
    }
  }
  if (value && typeof value === "object")
    return <RecordViewer value={value} original={text} />;
  return (
    <div
      className="recorded-prose"
      aria-label="Recorded content"
      role="region"
      tabIndex={0}
    >
      {text}
    </div>
  );
}

/** Display captured text and preserve capture uncertainty. */
export function CapturedValue({ value }: { value: CapturedText }) {
  if (value.status === "not_captured")
    return <Unknown>Content was not captured.</Unknown>;
  if (value.status === "unavailable")
    return <Unknown>Content is unavailable.</Unknown>;
  return (
    <>
      {value.status === "truncated" && (
        <p className="text-warn">Captured preview is incomplete.</p>
      )}
      <RecordedText text={value.text} />
    </>
  );
}

const contentLabels: Record<ContentSummary["field"], string> = {
  task_output: "Full recorded task output",
  tool_output: "Full recorded tool output",
  model_request: "Full recorded model request",
  model_response: "Full recorded model response",
  extraction_new_messages: "Captured conversation parts",
  extraction_recent_messages: "Full recorded recent messages",
  extraction_existing_memories: "Full recorded existing memories",
  extraction_response: "Full recorded extraction response",
};

/** Present authorized full text in one bounded field part at a time. */
export function ContentFields({
  source,
  event,
  fields,
}: {
  source: string;
  event: string;
  fields?: ContentSummary[] | undefined;
}) {
  return fields?.map((summary) => (
    <ContentField
      key={summary.field}
      source={source}
      event={event}
      summary={summary}
    />
  ));
}

function ContentField({
  source,
  event,
  summary,
}: {
  source: string;
  event: string;
  summary: ContentSummary;
}) {
  return (
    <DetailDialog title={contentLabels[summary.field]}>
      <ContentParts source={source} event={event} summary={summary} />
    </DetailDialog>
  );
}

function ContentParts({
  source,
  event,
  summary,
}: {
  source: string;
  event: string;
  summary: ContentSummary;
}) {
  const [index, setIndex] = useState(0);
  const part = useQuery({
    queryKey: ["content", source, event, summary.field, index],
    queryFn: ({ signal }) =>
      readContentPart(source, event, summary.field, index, signal),
  });

  return (
    <div className="content-part">
      {summary.status === "partial" && (
        <Unknown>
          Capture incomplete. Received {summary.received} of {summary.chunks}{" "}
          parts.
        </Unknown>
      )}
      {summary.chunks > 1 && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-muted">
            Part {index + 1} of {summary.chunks}
          </p>
          <div className="flex gap-2">
            <button
              className="button"
              disabled={index === 0}
              onClick={() => {
                setIndex(index - 1);
              }}
            >
              Previous part
            </button>
            <button
              className="button"
              disabled={index + 1 === summary.chunks}
              onClick={() => {
                setIndex(index + 1);
              }}
            >
              Next part
            </button>
          </div>
        </div>
      )}
      {part.isPending && <Loading>Loading the authorized part…</Loading>}
      {part.isError && <ReadError error={part.error} />}
      {part.isSuccess && <RecordedText text={part.data} />}
    </div>
  );
}
