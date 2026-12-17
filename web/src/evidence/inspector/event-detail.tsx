import type { Event } from "../../journal/evidence/event";
import {
  capturedEvent,
  capturedMemory,
  capturedRun,
} from "../../journal/evidence/references";
import { Unknown } from "../../ui/status";
import { eventTitle } from "../event-title";
import { CapturedValue, ContentFields, RecordedText } from "./content";
import { EvidenceLink } from "../links";
import { SnapshotRecords } from "../snapshot-records";
import { TaskInput } from "./task-input";

function VersionLinks({
  versions,
  truncated,
}: {
  versions: { text: string | null; version_id: string }[];
  truncated: boolean;
}) {
  return (
    <>
      <ul className="reference-list">
        {versions.map((version) => (
          <li key={version.version_id}>
            <p className="line-clamp-3 wrap-anywhere">
              {version.text ?? "Content is unavailable."}
            </p>
            <EvidenceLink reference={capturedMemory(version.version_id)}>
              Open observed version
            </EvidenceLink>
          </li>
        ))}
      </ul>
      {truncated && (
        <Unknown>Additional versions are outside this result.</Unknown>
      )}
    </>
  );
}

/** Show an exact event and preserve any saved Journal position on its run link. */
export function EventDetail({
  event,
  runThrough,
}: {
  event: Event;
  runThrough: string | null | undefined;
}) {
  const {
    source_id: source,
    observation: { payload, event_id: id, run_id, authentication },
  } = event;
  const isTool = payload.kind === "operation" && payload.name === "tool";
  const historicalWriteEvidence =
    runThrough !== undefined &&
    (payload.kind === "mutation" ||
      (payload.kind === "operation" && payload.name === "extract"));
  const attachedMessages =
    payload.kind === "operation" &&
    payload.name === "extract" &&
    payload.inputs.new_messages.status === "not_captured"
      ? event.contents?.find(({ field }) => field === "extraction_new_messages")
      : undefined;

  return (
    <div className="detail-stack">
      <section>
        <h3>{eventTitle(payload)}</h3>
        <p className="text-muted">
          Recorded{" "}
          <time dateTime={event.received_at}>
            {new Date(event.received_at).toLocaleString()}
          </time>
        </p>
        {(payload.kind === "task_started" ||
          payload.kind === "context_use" ||
          payload.kind === "task_result" ||
          isTool) &&
          run_id && (
            <EvidenceLink reference={capturedRun(source, run_id, runThrough)}>
              {runThrough === undefined
                ? "Open latest run"
                : "Open run at saved position"}
            </EvidenceLink>
          )}
      </section>
      {payload.kind === "operation" && payload.name === "extract" && (
        <>
          <section>
            <h4>Extraction inputs</h4>
            <dl className="detail-stack">
              <div>
                <dt>New messages</dt>
                <dd>
                  {attachedMessages ? (
                    <ContentFields
                      source={source}
                      event={id}
                      fields={[attachedMessages]}
                    />
                  ) : (
                    <CapturedValue value={payload.inputs.new_messages} />
                  )}
                </dd>
              </div>
              <div>
                <dt>Recent messages</dt>
                <dd>
                  <CapturedValue value={payload.inputs.recent_messages} />
                </dd>
              </div>
              <div>
                <dt>Existing memories</dt>
                <dd>
                  <CapturedValue value={payload.inputs.existing_memories} />
                </dd>
              </div>
            </dl>
          </section>
          <section>
            <h4>Extraction response</h4>
            <p className="text-muted">{payload.status}</p>
            <CapturedValue value={payload.output} />
          </section>
          {!historicalWriteEvidence && (
            <section>
              <h4>Confirmed writes</h4>
              {event.operation_writes &&
              event.operation_writes.writes.length > 0 ? (
                <VersionLinks
                  versions={event.operation_writes.writes}
                  truncated={event.operation_writes.truncated}
                />
              ) : (
                <Unknown>
                  No confirmed writes could be linked to this extraction.
                </Unknown>
              )}
            </section>
          )}
        </>
      )}
      {payload.kind === "operation" && payload.name === "memory" && (
        <p>
          The {payload.inputs.action} call {payload.status}. A change may have
          committed before the call ended.
        </p>
      )}
      {isTool && (
        <section>
          <h4>{payload.inputs.tool_name}</h4>
          <p className="text-muted">{payload.status}</p>
          <h5>Arguments</h5>
          <CapturedValue value={payload.inputs.arguments} />
          <h5>Result</h5>
          {event.contents?.length ? (
            <ContentFields source={source} event={id} fields={event.contents} />
          ) : (
            <CapturedValue value={payload.output} />
          )}
        </section>
      )}
      {payload.kind === "mutation" && (
        <section>
          <h4>
            {payload.change === "write" ? "Memory text" : "Deleted memory"}
          </h4>
          {payload.change === "write" && <RecordedText text={payload.text} />}
          {payload.change === "write" &&
            !historicalWriteEvidence &&
            !event.operation_event_id && (
              <Unknown>No extraction could be verified for this write.</Unknown>
            )}
          {payload.change === "delete" && (
            <div className="detail-stack">
              <h4>Retained observed versions</h4>
              {event.deletion_history &&
              event.deletion_history.versions.length > 0 ? (
                <VersionLinks
                  versions={event.deletion_history.versions}
                  truncated={event.deletion_history.truncated}
                />
              ) : (
                <Unknown>
                  The earlier version was not observed in this view.
                </Unknown>
              )}
              <p className="text-muted">
                Versions listed by Journal receipt. Native write order is
                unverified.
              </p>
            </div>
          )}
        </section>
      )}
      {payload.kind === "state_observed" && (
        <section>
          <h4>Captured state</h4>
          {payload.members === undefined ? (
            <RecordedText text={payload.text} />
          ) : (
            <>
              <p>{payload.members.length} recorded memories in this snapshot</p>
              <SnapshotRecords source={source} members={payload.members} />
              {payload.snapshot.through_event && (
                <EvidenceLink
                  reference={capturedEvent(
                    payload.snapshot.through_event.source_id,
                    payload.snapshot.through_event.event_id,
                  )}
                >
                  Open task entry
                </EvidenceLink>
              )}
            </>
          )}
          <p className="text-muted">
            Verified at {payload.snapshot.captured_at}
          </p>
        </section>
      )}
      {payload.kind === "retrieval" && (
        <section>
          <h4>Returned by the backend</h4>
          <RecordedText text={payload.query} />
          <ol className="reference-list">
            {payload.hits.map((hit, index) => {
              const version = event.recall_versions[index];
              return (
                <li key={index}>
                  <span className="text-muted">Position {index + 1}</span>
                  <p className="wrap-anywhere">{hit.text}</p>
                  {version ? (
                    <EvidenceLink reference={capturedMemory(version)}>
                      Open observed version
                    </EvidenceLink>
                  ) : (
                    <p className="text-warn">Version unverified.</p>
                  )}
                </li>
              );
            })}
          </ol>
          {payload.hits.length === 0 && <p>The backend returned no matches.</p>}
        </section>
      )}
      {payload.kind === "task_started" && (
        <section className="detail-stack">
          <TaskInput value={payload.input} />
          {authentication && (
            <details className="content-field">
              <summary>Task caller</summary>
              <dl className="details">
                <div>
                  <dt>Issuer</dt>
                  <dd>{authentication.principal.issuer}</dd>
                </div>
                <div>
                  <dt>Subject</dt>
                  <dd>{authentication.principal.subject}</dd>
                </div>
                <div>
                  <dt>Method</dt>
                  <dd>{authentication.method}</dd>
                </div>
              </dl>
            </details>
          )}
        </section>
      )}
      {payload.kind === "context_use" && (
        <section>
          <h4>Submitted context</h4>
          {payload.model && <p className="text-muted">{payload.model}</p>}
          {payload.memories.map((memory, index) => (
            <CapturedValue key={index} value={memory.injected} />
          ))}
          <details>
            <summary>Model request and response</summary>
            <h5>Request</h5>
            <CapturedValue value={payload.request} />
            <h5>Response</h5>
            <CapturedValue value={payload.response} />
          </details>
        </section>
      )}
      {payload.kind === "task_result" && (
        <section>
          <h4>Observed outcome</h4>
          <p>{payload.outcome}</p>
          <RecordedText
            text={
              payload.output === null
                ? null
                : JSON.stringify(payload.output, null, 2)
            }
          />
        </section>
      )}
      {!isTool && (
        <>
          {historicalWriteEvidence && (event.contents?.length ?? 0) > 0 && (
            <p className="text-muted">
              Attachments reflect what the Journal can provide today.
            </p>
          )}
          <ContentFields
            source={source}
            event={id}
            fields={event.contents?.filter(
              (field) => field !== attachedMessages,
            )}
          />
        </>
      )}
      <div className="flex flex-wrap gap-3">
        {event.observed_version_id && (
          <EvidenceLink reference={capturedMemory(event.observed_version_id)}>
            Open observed version
          </EvidenceLink>
        )}
        {!historicalWriteEvidence && event.failure_event_id && (
          <EvidenceLink
            reference={capturedEvent(source, event.failure_event_id)}
          >
            Open failed or cancelled memory call
          </EvidenceLink>
        )}
        {!historicalWriteEvidence && event.operation_event_id && (
          <EvidenceLink
            reference={capturedEvent(source, event.operation_event_id)}
          >
            Open extraction
          </EvidenceLink>
        )}
      </div>
    </div>
  );
}
