import type { JournalReader } from "../../journal/client";
import { MemorySources } from "../evidence/memory-sources";
import { EventLink, RunLink, VersionLink } from "../../ui/evidence-links";
import { ObservedContent } from "../../ui/observed-content";
import { RecallHits } from "../../ui/recall-hits";
import { TaskIdentity } from "../../ui/task-identity";
import { TaskInput } from "../../ui/task-input";
import { TaskResultDetails } from "../../ui/task-result-details";
import { eventTitle } from "./event-title";
import { OperationDetails } from "./operation-details";
import type { Event } from "./schema";

/** Render a captured observation and its historical links. */
export function EventCard(
  props: { item: Event } & (
    { detail: false } | { detail: true; read: JournalReader }
  ),
) {
  const { item, detail } = props;
  const { payload, event_id: id, session_id: session } = item.observation;
  const scope = props.detail
    ? {
        source: item.source_id,
        event: id,
        read: props.read,
        summaries: item.contents,
      }
    : undefined;
  const contextContent = scope?.summaries?.find(
    ({ field }) => field === "model_context",
  );
  const deletion = payload.kind === "mutation" && payload.change === "delete";
  const runId =
    payload.kind === "task_started" ||
    payload.kind === "context_use" ||
    payload.kind === "task_result"
      ? payload.run_id
      : undefined;
  const accent = {
    operation: "border-s-violet-500",
    mutation: deletion ? "border-s-rose-600" : "border-s-emerald-600",
    state_observed: "border-s-teal-600",
    retrieval: "border-s-sky-600",
    capture_gap: "border-s-amber-600",
    task_started: "border-s-slate-500",
    context_use: "border-s-indigo-500",
    task_result: "border-s-slate-500",
  }[payload.kind];
  return (
    <article className={`entry border-s-4 ${accent}`}>
      <div className="entry-heading">
        {!detail && (
          <h2 className="mb-0 text-lg font-semibold">
            <EventLink source={item.source_id} id={id}>
              {eventTitle(item)}
            </EventLink>
          </h2>
        )}
        <time className="text-sm text-muted">
          {detail && "Journal received "}
          {item.received_at} UTC
        </time>
      </div>
      {payload.kind === "operation" && (
        <>
          <p className="mb-1 text-sm font-medium text-muted">
            {
              {
                returned: "Model returned a response",
                failed: "Extraction failed",
                cancelled: "Extraction cancelled",
              }[payload.status]
            }
          </p>
          {scope && (
            <OperationDetails
              operation={payload}
              writes={item.operation_writes}
              scope={scope}
            />
          )}
        </>
      )}
      {deletion && (
        <DeletionHistory history={item.deletion_history} detail={detail} />
      )}
      {payload.kind === "mutation" && payload.change === "write" && (
        <>
          <p className={detail ? "memory-text" : "memory-text line-clamp-2"}>
            {payload.text}
          </p>
          <div className="flex flex-wrap gap-x-5 gap-y-2 border-s-2 border-emerald-300 ps-3">
            {item.observed_version_id && (
              <VersionLink id={item.observed_version_id}>
                View memory
              </VersionLink>
            )}
            {item.operation_event_id && (
              <EventLink source={item.source_id} id={item.operation_event_id}>
                View extraction
              </EventLink>
            )}
          </div>
          {detail &&
            item.observation.operation_id &&
            !item.operation_event_id && (
              <p className="text-sm text-muted">
                Extraction details are unavailable.
              </p>
            )}
        </>
      )}
      {payload.kind === "state_observed" && (
        <>
          <p className="text-sm text-muted">
            Snapshot at <time>{payload.snapshot.captured_at}</time>
          </p>
          <p className="memory-text">{payload.text}</p>
          {item.observed_version_id && (
            <VersionLink id={item.observed_version_id}>View memory</VersionLink>
          )}
        </>
      )}
      {payload.kind === "retrieval" && (
        <>
          <p className={detail ? "memory-text" : "memory-text line-clamp-2"}>
            {payload.query}
          </p>
          {detail ? (
            <RecallHits
              hits={payload.hits.map(({ native_id, text }, index) => ({
                native_id,
                text,
                version_id: item.recall_versions[index] ?? null,
              }))}
            />
          ) : (
            <p className="my-1 text-sm text-muted">
              {payload.hits.length === 0
                ? "No memories returned"
                : `${payload.hits.length.toString(10)} returned`}
            </p>
          )}
        </>
      )}
      {payload.kind === "capture_gap" && (
        <p>{payload.dropped} observation(s) could not be delivered.</p>
      )}
      {payload.kind === "task_started" && (
        <>
          <TaskInput input={payload.input} preview={!detail} />
          {detail && (
            <TaskIdentity authentication={item.observation.authentication} />
          )}
        </>
      )}
      {payload.kind === "context_use" && (
        <div className="mt-2 border-s-2 border-indigo-300 ps-3">
          {scope && contextContent ? (
            <ObservedContent
              scope={scope}
              summary={contextContent}
              label="Read model context"
            />
          ) : (
            <p
              className={`my-1 whitespace-pre-wrap wrap-anywhere ${detail ? "" : "line-clamp-2"}`}
            >
              {payload.fragment ??
                (detail
                  ? "No context fragment was captured."
                  : "Open the event to inspect model context.")}
            </p>
          )}
        </div>
      )}
      {payload.kind === "context_use" && props.detail && (
        <MemorySources
          source={item.source_id}
          event={id}
          read={props.read}
          atContextEvent
          displayedFragment={contextContent ? null : payload.fragment}
        />
      )}
      {payload.kind === "task_result" &&
        (scope ? (
          <TaskResultDetails result={payload} scope={scope} />
        ) : (
          <p className="capitalize">{payload.outcome}</p>
        ))}
      {detail && runId && (
        <div className="mt-4 border-t border-rule pt-3 text-sm">
          <RunLink source={item.source_id} id={runId}>
            View run
          </RunLink>
        </div>
      )}
      {detail && (
        <details className="mt-4 border-t border-rule pt-2 text-sm text-muted">
          <summary className="cursor-pointer">Event details</summary>
          <dl className="details-grid">
            <div>
              <dt>Source</dt>
              <dd>{item.source_id}</dd>
            </div>
            {session && (
              <div>
                <dt>Session</dt>
                <dd>{session}</dd>
              </div>
            )}
            {(payload.kind === "mutation" ||
              payload.kind === "state_observed") && (
              <div>
                <dt>Record ID</dt>
                <dd>{payload.native_id}</dd>
              </div>
            )}
            {payload.kind === "state_observed" && (
              <>
                <div>
                  <dt>Native scope</dt>
                  <dd>{payload.snapshot.native_scope}</dd>
                </div>
                <div>
                  <dt>Scope lifecycle</dt>
                  <dd>{payload.snapshot.scope_lifecycle}</dd>
                </div>
              </>
            )}
            <div>
              <dt>Journal position</dt>
              <dd>{item.position}</dd>
            </div>
            {runId && (
              <div>
                <dt>Run ID</dt>
                <dd>{runId}</dd>
              </div>
            )}
          </dl>
        </details>
      )}
    </article>
  );
}

function DeletionHistory({
  history,
  detail,
}: {
  history: Event["deletion_history"];
  detail: boolean;
}) {
  const preview = history?.versions[0];
  if (!preview) {
    return (
      <p className="my-1 text-sm text-muted">
        No historical text was captured for this record.
      </p>
    );
  }
  if (!detail) {
    return (
      <p className="my-1 line-clamp-2 whitespace-pre-wrap wrap-anywhere">
        {preview.text}
      </p>
    );
  }
  return (
    <section aria-label="Recorded history" className="mt-3">
      <h3 className="text-base font-semibold">Recorded history</h3>
      {history.versions.length > 1 && (
        <p className="my-1 text-sm text-muted">
          Ordered by when the Journal received each version.
        </p>
      )}
      <ul className="divide-y divide-rule">
        {history.versions.map((version) => (
          <li className="py-2" key={version.version_id}>
            <p className="my-1 whitespace-pre-wrap wrap-anywhere">
              {version.text}
            </p>
            <VersionLink id={version.version_id}>View version</VersionLink>
          </li>
        ))}
      </ul>
      {history.truncated && (
        <small>Showing the 20 most recently recorded versions.</small>
      )}
    </section>
  );
}
