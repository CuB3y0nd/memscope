import { EventLink, VersionLink } from "../../ui/evidence-links";
import { TaskIdentity } from "../../ui/task-identity";
import { TaskInput } from "../../ui/task-input";
import { TaskResultDetails } from "../../ui/task-result-details";
import { RunRecalls } from "./run-recalls";
import type { RunEvidence } from "./schema";

/**
 * Show the entry, recall, context, and terminal evidence captured for a task.
 *
 * Each can arrive independently. Preserve the distinction between an absent
 * observation, an observed failure, and an available recorded answer.
 */
export function RunInspector({ run }: { run: RunEvidence }) {
  const { start, context, result } = run;
  const retrieval = context?.retrieval;
  return (
    <>
      <details className="entry">
        <summary className="cursor-pointer text-sm text-muted">
          Run details
        </summary>
        <dl className="details-grid">
          <div>
            <dt>Run ID</dt>
            <dd>
              <code>{run.run_id}</code>
            </dd>
          </div>
          <div>
            <dt>Source</dt>
            <dd>{run.source_id}</dd>
          </div>
          <div>
            <dt>Session</dt>
            <dd>
              <code>{run.session_id}</code>
            </dd>
          </div>
        </dl>
      </details>
      <section aria-label="Recorded task input" className="entry">
        <h2>Recorded task input</h2>
        <TaskIdentity authentication={start?.authentication} />
        {start ? (
          <>
            <TaskInput input={start.input} />
            <EventLink source={run.source_id} id={start.event_id}>
              Open task start event
            </EventLink>
          </>
        ) : (
          <p role="status">No task start was recorded.</p>
        )}
      </section>
      <RunRecalls evidence={run.recalls} context={retrieval} />
      <section className="entry">
        <h2>Recorded model context</h2>
        {context?.fragment ? (
          <>
            <p className="memory-text">{context.fragment}</p>
            {retrieval ? (
              <dl className="evidence">
                <div>
                  <dt>Recall</dt>
                  <dd>
                    <EventLink
                      source={retrieval.source_id}
                      id={retrieval.event_id}
                    >
                      Open recall · result {retrieval.position + 1}
                    </EventLink>
                  </dd>
                </div>
                <div>
                  <dt>Version</dt>
                  <dd>
                    {retrieval.version_id ? (
                      <VersionLink id={retrieval.version_id}>
                        View memory
                      </VersionLink>
                    ) : (
                      "Original version unverified"
                    )}
                  </dd>
                </div>
              </dl>
            ) : (
              <p role="status">The source of this fragment is unverified.</p>
            )}
          </>
        ) : (
          <p role="status">No context fragment was captured.</p>
        )}
        {context && (
          <EventLink source={run.source_id} id={context.event_id}>
            Open context event
          </EventLink>
        )}
      </section>
      <section className="entry">
        <h2>Recorded task result</h2>
        {result ? (
          <>
            <TaskResultDetails result={result} />
            <EventLink source={run.source_id} id={result.event_id}>
              Open task result event
            </EventLink>
          </>
        ) : (
          <p role="status">
            Task outcome unknown. No terminal event was recorded.
          </p>
        )}
      </section>
    </>
  );
}
