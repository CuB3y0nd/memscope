import { useEffect, useRef, useState } from "react";
import { Unknown } from "../../../ui/status";
import { HighlightedText } from "../../highlighted-text";

const roles = new Map([
  ["user", "User"],
  ["assistant", "Assistant"],
  ["system", "System"],
  ["developer", "Developer"],
  ["tool", "Tool"],
]);
const windowSize = 3;
const previewSize = 300;

/** A verified selection's position in the complete displayed conversation. */
export type TranscriptSelection = { start: number; text: string };

type Turn = { start: number; role: string | undefined; text: string };

/** Format the captured role prefixes, retaining source offsets and multiline text. */
function turnsIn(text: string): Turn[] {
  const turns: Turn[] = [];
  let start = 0;
  let role: string | undefined;
  for (const match of text.matchAll(
    /^(user|assistant|system|developer|tool): /gm,
  )) {
    const end = match.index;
    if (end > start)
      turns.push({
        start,
        role,
        text: text.slice(start, end).replace(/\r?\n$/, ""),
      });
    role = roles.get(match[1] ?? "");
    start = end + match[0].length;
  }
  if (start < text.length)
    turns.push({ start, role, text: text.slice(start).replace(/\r?\n$/, "") });
  return turns;
}

/** Show a short window of real messages and reveal more only on request. */
export function Transcript({
  text,
  selection,
  onLoadMore,
  loadingMore = false,
}: {
  text: string;
  selection?: TranscriptSelection | undefined;
  onLoadMore?: (() => void) | undefined;
  loadingMore?: boolean;
}) {
  const [earlier, setEarlier] = useState(0);
  const [later, setLater] = useState(0);
  const mark = useRef<HTMLLIElement>(null);
  const turns = turnsIn(text);
  const focused = selection
    ? turns.findIndex(
        ({ start, text }) =>
          selection.start >= start &&
          selection.start + selection.text.length <= start + text.length,
      )
    : -1;
  useEffect(() => {
    if (focused >= 0) mark.current?.scrollIntoView({ block: "center" });
  }, [focused]);

  if (turns.length === 0) return <p className="text-muted">Empty.</p>;

  const initialStart = Math.min(
    Math.max(0, focused - 1),
    Math.max(0, turns.length - windowSize),
  );
  const start = Math.max(0, initialStart - earlier);
  const end = Math.min(turns.length, initialStart + windowSize + later);
  return (
    <>
      {selection && focused < 0 && (
        <Unknown>The selection cannot be shown within one message.</Unknown>
      )}
      {start > 0 && (
        <button
          className="button quiet conversation-more"
          type="button"
          onClick={() => {
            setEarlier(earlier + windowSize);
          }}
        >
          Show earlier messages
        </button>
      )}
      <ol className="conversation-turns">
        {turns.slice(start, end).map((turn, index) => {
          const selected = start + index === focused ? selection : undefined;
          return (
            <li
              key={turn.start}
              ref={selected ? mark : undefined}
              data-highlighted={selected ? "true" : undefined}
            >
              {turn.role && (
                <span
                  className={
                    turn.role === "User" ? "text-accent" : "text-muted"
                  }
                >
                  {turn.role}
                </span>
              )}
              <Message turn={turn} selection={selected} />
            </li>
          );
        })}
      </ol>
      {(end < turns.length || onLoadMore) && (
        <button
          className="button quiet conversation-more"
          type="button"
          disabled={loadingMore}
          onClick={() => {
            if (end === turns.length) onLoadMore?.();
            setLater(later + windowSize);
          }}
        >
          {loadingMore ? "Reading…" : "Show later messages"}
        </button>
      )}
    </>
  );
}

function Message({
  turn,
  selection,
}: {
  turn: Turn;
  selection: TranscriptSelection | undefined;
}) {
  const [expanded, setExpanded] = useState(false);
  const characters = Array.from(turn.text);
  const clipped = characters.length > previewSize && !expanded;
  const offset = selection ? selection.start - turn.start : 0;
  const before = selection ? turn.text.slice(0, offset) : "";
  const after = selection
    ? turn.text.slice(offset + selection.text.length)
    : "";
  const visibleBefore = clipped
    ? Array.from(before).slice(-150).join("")
    : before;
  const visibleAfter = clipped
    ? Array.from(after).slice(0, 150).join("")
    : after;
  return (
    <>
      <p>
        {selection ? (
          <HighlightedText
            excerpt={{
              before: visibleBefore,
              after: visibleAfter,
              highlight: selection.text,
              earlier: visibleBefore !== before,
              later: visibleAfter !== after,
            }}
          />
        ) : clipped ? (
          `${characters.slice(0, previewSize).join("")}…`
        ) : (
          turn.text
        )}
      </p>
      {characters.length > previewSize && (
        <button
          className="button quiet conversation-message-toggle"
          type="button"
          aria-expanded={expanded}
          onClick={() => {
            setExpanded(!expanded);
          }}
        >
          {expanded ? "Show less" : "Expand message"}
        </button>
      )}
    </>
  );
}
