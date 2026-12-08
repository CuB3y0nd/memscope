import { EventLink, RunLink, VersionLink } from "../../ui/evidence-links";
import { TaskResultDetails } from "../../ui/task-result-details";
import { OperationDetails } from "./operation-details";
import type { Event } from "./schema";

/** Render a captured observation and its historical links. */
export function EventCard({ item, detail }: { item: Event; detail: boolean }) {
  const { payload, event_id: id, session_id: session } = item.observation;
  const label = {
    operation: "Memory extraction",
    mutation:
      payload.kind === "mutation" && payload.change === "delete"
        ? "Deletion recorded"
        : "Memory written",
    retrieval: "Memory recalled",
    capture_gap: "Capture gap",
    context_use: "Model context recorded",
    task_result: "Task result recorded",
  }[payload.kind];
  return (
    <article
      className={`entry ${payload.kind === "capture_gap" ? "border-l-4 border-l-[#af7020]" : ""}`}
    >
      <div className="entry-heading">
        <h2 className="mb-0 text-lg font-semibold">
          {"run_id" in payload ? (
            <RunLink source={item.source_id} id={payload.run_id}>
              {label}
            </RunLink>
          ) : detail ? (
            label
          ) : (
            <EventLink source={item.source_id} id={id}>
              {label}
            </EventLink>
          )}
        </h2>
        <time className="text-sm text-muted">{item.received_at} UTC</time>
      </div>
      {payload.kind === "operation" && (
        <>
          <p className="capitalize">{payload.status}</p>
          {detail && (
            <OperationDetails
              operation={payload}
              writes={item.operation_writes}
            />
          )}
        </>
      )}
      {payload.kind === "mutation" && payload.change === "write" && (
        <>
          <p className="memory-text">{payload.text}</p>
          <div className="flex flex-wrap gap-x-5 gap-y-2">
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
      {payload.kind === "retrieval" && (
        <>
          <p className="memory-text">{payload.query}</p>
          <ol className="my-2 list-decimal pl-6 [&>li]:wrap-anywhere [&>li]:py-1">
            {payload.hits.map((hit, index) => {
              const linked = item.recall_versions[index];
              return (
                <li key={index}>
                  <div>{hit.text}</div>
                  {linked ? (
                    <VersionLink id={linked}>View memory</VersionLink>
                  ) : (
                    <small>Original version unverified</small>
                  )}
                </li>
              );
            })}
          </ol>
          {payload.hits.length === 0 && <p>No memories returned.</p>}
        </>
      )}
      {payload.kind === "capture_gap" && (
        <p>{payload.dropped} observation(s) could not be delivered.</p>
      )}
      {detail && payload.kind === "context_use" && (
        <p className="memory-text">
          {payload.fragment ?? "No context fragment was captured."}
        </p>
      )}
      {payload.kind === "task_result" &&
        (detail ? (
          <TaskResultDetails result={payload} />
        ) : (
          <p className="capitalize">{payload.outcome}</p>
        ))}
      {detail && (
        <details className="mt-4 border-t border-rule pt-2 text-sm text-muted">
          <summary className="cursor-pointer">Event details</summary>
          <dl className="mt-2 space-y-1 wrap-anywhere">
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
            {payload.kind === "mutation" && (
              <div>
                <dt>Record ID</dt>
                <dd>{payload.native_id}</dd>
              </div>
            )}
            <div>
              <dt>Journal position</dt>
              <dd>{item.position}</dd>
            </div>
          </dl>
        </details>
      )}
    </article>
  );
}
