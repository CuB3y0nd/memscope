import { Disclosure } from "../../../ui/disclosure";
import type { Event } from "../../../journal/evidence/event";
import type {
  ConversationHighlight,
  FindingDetail,
} from "../../../journal/evidence/finding";
import {
  capturedEvent,
  capturedMemory,
  capturedRun,
} from "../../../journal/evidence/references";
import { Unknown } from "../../../ui/status";
import { EvidenceLink } from "../../links";
import { SnapshotRecords } from "../../snapshot-records";
import {
  CapturedValue,
  ContentFields,
  RecordedText,
  RequestedModel,
} from "../content";
import { TaskInput } from "../task-input";
import { StoredMemory, WriteLineage } from "../memory-lineage";
import { ExtractionDetail } from "./extraction";
import { VersionLinks } from "./versions";
import { WriteFindings } from "./write";

/** Show an exact event and preserve any saved Journal position on its run link. */
export function EventDetail({
  event,
  runThrough,
  conversation,
  checkedFinding,
}: {
  event: Event;
  runThrough: string | null | undefined;
  conversation: ConversationHighlight | null | undefined;
  checkedFinding: FindingDetail | undefined;
}) {
  const {
    source_id: source,
    observation: { payload, event_id: id, run_id, authentication },
  } = event;
  const isTool = payload.kind === "operation" && payload.name === "tool";
  const isExtraction =
    payload.kind === "operation" && payload.name === "extract";
  const isWrite = payload.kind === "mutation" && payload.change === "write";
  const historicalWriteEvidence =
    runThrough !== undefined && (payload.kind === "mutation" || isExtraction);
  const failure = historicalWriteEvidence ? undefined : event.failure_event_id;
  const writeFindings = isWrite && (
    <WriteFindings
      source={source}
      write={id}
      historical={historicalWriteEvidence}
      checkedFinding={checkedFinding}
    />
  );
  return (
    <div className="detail-stack">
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
      {isExtraction && (
        <ExtractionDetail
          key={id}
          event={event}
          extraction={payload}
          showWrites={!historicalWriteEvidence}
          conversation={conversation}
        />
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
      {isWrite &&
        (!historicalWriteEvidence && event.observed_version_id ? (
          <WriteLineage
            write={event}
            text={payload.text}
            findings={writeFindings}
          />
        ) : (
          <section className="detail-stack" aria-label="Memory write evidence">
            <StoredMemory text={payload.text} />
            {writeFindings}
          </section>
        ))}
      {isWrite && historicalWriteEvidence && (
        <EvidenceLink reference={capturedEvent(source, id)}>
          View latest lineage
        </EvidenceLink>
      )}
      {payload.kind === "mutation" && payload.change === "delete" && (
        <section>
          <h4>Deleted memory</h4>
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
            <Disclosure className="content-field" label="Task caller">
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
            </Disclosure>
          )}
        </section>
      )}
      {payload.kind === "context_use" && (
        <section>
          <h4>Submitted context</h4>
          <RequestedModel name={payload.model} />
          {payload.memories.map((memory, index) => (
            <CapturedValue key={index} value={memory.injected} />
          ))}
          {[
            {
              field: "model_request",
              label: "Model request",
              value: payload.request,
            },
            {
              field: "model_response",
              label: "Model response",
              value: payload.response,
            },
          ].map(({ field, label, value }) => {
            const attachment = event.contents?.find(
              (item) => item.field === field,
            );
            return attachment ? (
              <ContentFields
                key={field}
                source={source}
                event={id}
                fields={[attachment]}
              />
            ) : (
              <Disclosure key={field} className="content-field" label={label}>
                <div className="content-part">
                  <CapturedValue value={value} />
                </div>
              </Disclosure>
            );
          })}
        </section>
      )}
      {payload.kind === "task_result" && (
        <section>
          <h4>Observed outcome</h4>
          <p>{payload.outcome}</p>
          <RecordedText
            text={
              typeof payload.output === "string" || payload.output === null
                ? payload.output
                : JSON.stringify(payload.output, null, 2)
            }
          />
        </section>
      )}
      {!isTool && !isExtraction && payload.kind !== "context_use" && (
        <>
          {historicalWriteEvidence && (event.contents?.length ?? 0) > 0 && (
            <p className="text-muted">
              Attachments reflect what the Journal can provide today.
            </p>
          )}
          <ContentFields source={source} event={id} fields={event.contents} />
        </>
      )}
      {!isWrite && event.observed_version_id && (
        <EvidenceLink reference={capturedMemory(event.observed_version_id)}>
          Open observed version
        </EvidenceLink>
      )}
      {failure && (
        <EvidenceLink reference={capturedEvent(source, failure)}>
          Open failed or cancelled memory call
        </EvidenceLink>
      )}
    </div>
  );
}
