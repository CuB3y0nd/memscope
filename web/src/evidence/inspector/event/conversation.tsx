import { skipToken, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import {
  readContentPart,
  type ContentSummary,
} from "../../../journal/evidence/content";
import type { Event } from "../../../journal/evidence/event";
import type { ConversationHighlight } from "../../../journal/evidence/finding";
import type { CapturedText } from "../../../journal/evidence/schema";
import { Loading, ReadError, Unknown } from "../../../ui/status";
import { CapturedValue, ContentFields } from "../content";
import { Transcript } from "./transcript";

const partConcurrency = 6;
const maxFocusedParts = 256;

/** Read conversation evidence and reveal the checked selection only on an exact match. */
export function ConversationInput({
  event,
  field,
  value,
  focus,
}: {
  event: Event;
  field: ConversationHighlight["field"];
  value: CapturedText;
  focus: ConversationHighlight | null | undefined;
}) {
  const attachment = event.contents?.find((part) => part.field === field);
  const label =
    field === "extraction_recent_messages"
      ? "Recent Messages"
      : "Conversation input";
  return (
    <section className="conversation-input" aria-label={label}>
      <div className="conversation-heading">
        <h4>{label}</h4>
      </div>
      {focus === null && (
        <Unknown>
          The finding has no verified location in this conversation.
        </Unknown>
      )}
      {"text" in value ? (
        <>
          {value.status === "truncated" && (
            <Unknown>Capture incomplete.</Unknown>
          )}
          <CheckedTranscript text={value.text} focus={focus ?? undefined} />
        </>
      ) : value.status === "not_captured" && attachment ? (
        attachment.status === "available" ? (
          <AttachedConversation
            event={event}
            attachment={attachment}
            focus={focus ?? undefined}
          />
        ) : (
          <>
            {focus && (
              <Unknown>The recorded conversation is incomplete.</Unknown>
            )}
            <ContentFields
              source={event.source_id}
              event={event.observation.event_id}
              fields={[attachment]}
            />
          </>
        )
      ) : (
        <CapturedValue value={value} />
      )}
    </section>
  );
}

function AttachedConversation({
  event,
  attachment,
  focus,
}: {
  event: Event;
  attachment: ContentSummary;
  focus: ConversationHighlight | undefined;
}) {
  const {
    source_id: source,
    observation: { event_id: id },
  } = event;
  const { chunks, field } = attachment;
  const direct = Boolean(
    focus &&
    String(focus.byte_length) === attachment.byte_length &&
    chunks <= maxFocusedParts,
  );
  const parts = useInfiniteQuery({
    queryKey: ["conversation", source, id, field, direct],
    initialPageParam: 0,
    queryFn: async ({ pageParam, signal }) => {
      if (!direct) return readContentPart(source, id, field, pageParam, signal);
      const body: string[] = [];
      for (let first = 0; first < chunks; first += partConcurrency) {
        const count = Math.min(partConcurrency, chunks - first);
        body.push(
          ...(await Promise.all(
            Array.from({ length: count }, (_, index) =>
              readContentPart(source, id, field, first + index, signal),
            ),
          )),
        );
      }
      return body.join("");
    },
    getNextPageParam: (_last, pages) =>
      !direct && pages.length < chunks ? pages.length : undefined,
  });
  if (parts.isPending) return <Loading>Reading the conversation…</Loading>;
  const text = parts.data?.pages.join("");
  return (
    <>
      {text !== undefined && (
        <CheckedTranscript
          text={text}
          focus={direct ? focus : undefined}
          loadingMore={parts.isFetchingNextPage}
          onLoadMore={
            parts.hasNextPage
              ? () => {
                  void parts.fetchNextPage();
                }
              : undefined
          }
        />
      )}
      {focus && !direct && (
        <Unknown>
          The checked wording cannot be located in the recorded conversation.
        </Unknown>
      )}
      {parts.isError && <ReadError error={parts.error} />}
    </>
  );
}

function CheckedTranscript({
  text,
  focus,
  onLoadMore,
  loadingMore = false,
}: {
  text: string;
  focus: ConversationHighlight | undefined;
  onLoadMore?: (() => void) | undefined;
  loadingMore?: boolean;
}) {
  const match = useQuery({
    queryKey: ["conversation-highlight", focus, text],
    queryFn: focus ? () => verifiedText(text, focus) : skipToken,
    staleTime: Infinity,
  });
  if (focus && match.isPending)
    return <Loading>Locating the checked wording…</Loading>;
  return (
    <>
      {focus && !match.data && (
        <Unknown>
          The checked wording cannot be located in the recorded conversation.
        </Unknown>
      )}
      <Transcript
        key={match.data ? focus?.start : "unfocused"}
        text={text}
        selection={match.data ? focus : undefined}
        onLoadMore={onLoadMore}
        loadingMore={loadingMore}
      />
    </>
  );
}

/** Verify the exact captured operand before using an offset. */
async function verifiedText(text: string, focus: ConversationHighlight) {
  const bytes = new TextEncoder().encode(text);
  if (
    bytes.byteLength !== focus.byte_length ||
    text.slice(focus.start, focus.start + focus.text.length) !== focus.text
  )
    return false;
  if (!globalThis.isSecureContext) return false;
  const digest = await globalThis.crypto.subtle.digest("SHA-256", bytes);
  return (
    Array.from(new Uint8Array(digest), (byte) =>
      byte.toString(16).padStart(2, "0"),
    ).join("") === focus.sha256
  );
}
