import { useState } from "react";
import type { ContentSummary } from "../../../journal/evidence/content";
import type { Event, Operation } from "../../../journal/evidence/event";
import type { ConversationHighlight } from "../../../journal/evidence/finding";
import type { CapturedText } from "../../../journal/evidence/schema";
import { Unknown } from "../../../ui/status";
import { CapturedValue, ContentFields } from "../content";
import { ConversationInput } from "./conversation";
import { VersionLinks } from "./versions";

/** Show new input and confirmed writes first, with optional diagnostic context. */
export function ExtractionDetail({
  event,
  extraction,
  showWrites,
  conversation,
}: {
  event: Event;
  extraction: Operation;
  showWrites: boolean;
  conversation: ConversationHighlight | null | undefined;
}) {
  const [showConversation, setShowConversation] = useState(false);
  const {
    source_id: source,
    observation: { event_id: id },
    contents,
    operation_writes: writes,
  } = event;
  const { inputs, output, status } = extraction;
  const request = contents?.find(({ field }) => field === "model_request");

  function evidence(field: ContentSummary["field"], value: CapturedText) {
    const attachment = contents?.find((item) => item.field === field);
    return attachment && value.status === "not_captured" ? (
      <ContentFields source={source} event={id} fields={[attachment]} />
    ) : (
      <CapturedValue value={value} />
    );
  }

  return (
    <>
      {showWrites && (
        <section>
          <h4>Memories written by this extraction</h4>
          {writes && writes.writes.length > 0 ? (
            <VersionLinks
              versions={writes.writes}
              truncated={writes.truncated}
            />
          ) : status === "failed" ? (
            <Unknown>The extraction call failed.</Unknown>
          ) : status === "cancelled" ? (
            <Unknown>The extraction call was cancelled.</Unknown>
          ) : (
            <Unknown>
              No confirmed writes could be linked to this extraction.
            </Unknown>
          )}
        </section>
      )}
      {showWrites ? (
        <details
          className="content-field"
          onToggle={(event) => {
            setShowConversation(event.currentTarget.open);
          }}
        >
          <summary>View extraction conversation</summary>
          {showConversation && (
            <div className="content-part">
              <ConversationInput
                event={event}
                value={inputs.new_messages}
                focus={undefined}
              />
            </div>
          )}
        </details>
      ) : (
        <ConversationInput
          event={event}
          value={inputs.new_messages}
          focus={conversation}
        />
      )}
      <details className="content-field">
        <summary>Context used for extraction</summary>
        <dl className="content-part detail-stack">
          <div>
            <dt className="font-medium">Recent messages</dt>
            <dd>
              {evidence("extraction_recent_messages", inputs.recent_messages)}
            </dd>
          </div>
          <div>
            <dt className="font-medium">Existing memories</dt>
            <dd>
              {evidence(
                "extraction_existing_memories",
                inputs.existing_memories,
              )}
            </dd>
          </div>
        </dl>
        {request && (
          <div className="content-part">
            <ContentFields source={source} event={id} fields={[request]} />
          </div>
        )}
      </details>
      <details className="content-field">
        <summary>Extraction model response</summary>
        <div className="content-part">
          {evidence("extraction_response", output)}
        </div>
      </details>
    </>
  );
}
