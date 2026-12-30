import * as Tabs from "@radix-ui/react-tabs";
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
  const {
    source_id: source,
    observation: { event_id: id },
    contents,
    operation_writes: writes,
  } = event;
  const { inputs, output, status } = extraction;
  const request = contents?.find(({ field }) => field === "model_request");
  const recent = conversation?.field === "extraction_recent_messages";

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
          <h4>Memories Written by This Extraction</h4>
          {writes && writes.writes.length > 0 ? (
            <VersionLinks
              versions={writes.writes}
              truncated={writes.truncated}
              fromExtraction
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
      <Tabs.Root defaultValue="conversation" className="detail-tabs">
        <Tabs.List aria-label="Extraction Evidence">
          <Tabs.Trigger value="conversation">Conversation</Tabs.Trigger>
          <Tabs.Trigger value="context">Context</Tabs.Trigger>
          <Tabs.Trigger value="response">Model Response</Tabs.Trigger>
        </Tabs.List>
        <Tabs.Content value="conversation">
          <ConversationInput
            event={event}
            field={conversation?.field ?? "extraction_new_messages"}
            value={recent ? inputs.recent_messages : inputs.new_messages}
            focus={conversation}
          />
        </Tabs.Content>
        <Tabs.Content value="context">
          <dl className="detail-stack">
            <div>
              <dt className="font-medium">
                {recent ? "New Messages" : "Recent Messages"}
              </dt>
              <dd>
                {recent
                  ? evidence("extraction_new_messages", inputs.new_messages)
                  : evidence(
                      "extraction_recent_messages",
                      inputs.recent_messages,
                    )}
              </dd>
            </div>
            <div>
              <dt className="font-medium">Existing Memories</dt>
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
        </Tabs.Content>
        <Tabs.Content value="response">
          {evidence("extraction_response", output)}
        </Tabs.Content>
      </Tabs.Root>
    </>
  );
}
