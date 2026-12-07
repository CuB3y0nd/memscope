import { EventLink, VersionLink } from "../../ui/evidence-links";
import type { RunEvidence } from "./schema";

/** Show the context and structured output captured for a task. */
export function RunInspector({ run }: { run: RunEvidence }) {
  const { context, result } = run;
  const retrieval = context?.retrieval;
  return (
    <>
      <div className="entry">
        <dl className="evidence">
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
      </div>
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
                        Open observed version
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
        <h2>Recorded task output</h2>
        {result ? (
          <>
            <pre className="memory-text">
              <code>{JSON.stringify(result.output, null, 2)}</code>
            </pre>
            <dl className="evidence">
              <div>
                <dt>Recorded model</dt>
                <dd>{result.model}</dd>
              </div>
              <div>
                <dt>Evidence</dt>
                <dd>
                  <EventLink source={run.source_id} id={result.event_id}>
                    Open task result event
                  </EventLink>
                </dd>
              </div>
            </dl>
          </>
        ) : (
          <p role="status">No task output was captured.</p>
        )}
      </section>
    </>
  );
}
