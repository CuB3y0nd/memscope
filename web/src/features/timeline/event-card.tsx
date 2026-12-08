import { EventLink, RunLink, VersionLink } from "../../ui/evidence-links";
import { TaskResultDetails } from "../../ui/task-result-details";
import { OperationDetails } from "./operation-details";
import type { Event } from "./schema";

function Session({ value }: { value: string | null }) {
  return value && <span className="session">{value}</span>;
}

/** Render a captured observation and its historical links. */
export function EventCard({ item, detail }: { item: Event; detail: boolean }) {
  const { payload, event_id: id, session_id: session } = item.observation;
  const label = {
    operation: "Memory extraction",
    mutation: "Memory written",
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
        <strong>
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
        </strong>
        <span className="sequence">
          #{item.position} <time>Received {item.received_at} UTC</time>
        </span>
      </div>
      <Session value={session} />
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
      {payload.kind === "mutation" && (
        <>
          <p className="memory-text">{payload.text}</p>
          {item.observed_version_id && (
            <VersionLink id={item.observed_version_id}>
              Open observed version
            </VersionLink>
          )}
          {item.operation_event_id ? (
            <EventLink source={item.source_id} id={item.operation_event_id}>
              Open extraction event
            </EventLink>
          ) : (
            detail &&
            item.observation.operation_id && (
              <p>Extraction event unavailable.</p>
            )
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
                    <VersionLink id={linked}>Open observed version</VersionLink>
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
    </article>
  );
}
