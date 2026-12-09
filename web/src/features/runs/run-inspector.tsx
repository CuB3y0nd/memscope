import type { JournalReader } from "../../journal/client";
import { EventLink } from "../../ui/evidence-links";
import { ObservedContent } from "../../ui/observed-content";
import { TaskIdentity } from "../../ui/task-identity";
import { TaskInput } from "../../ui/task-input";
import { TaskResultDetails } from "../../ui/task-result-details";
import { RunEvidenceNote } from "./run-evidence-note";
import { MemorySources } from "../evidence/memory-sources";
import { RunRecalls } from "./run-recalls";
import type { RunEvidence } from "./schema";

/**
 * Show the entry, recall, context, and terminal evidence captured for a task.
 *
 * Each can arrive independently. Preserve the distinction between an absent
 * observation, an observed failure, and an available recorded answer.
 */
export function RunInspector({
  run,
  read,
}: {
  run: RunEvidence;
  read: JournalReader;
}) {
  const { start, context, result } = run;
  const contextContent = context?.contents?.find(
    ({ field }) => field === "model_context",
  );
  return (
    <>
      <RunEvidenceNote run={run} />
      <section aria-label="Recorded task input" className="entry">
        <h2>Recorded task input</h2>
        {start ? (
          <>
            <TaskInput input={start.input} />
            <TaskIdentity authentication={start.authentication} />
            <EventLink source={run.source_id} id={start.event_id}>
              Open task start event
            </EventLink>
          </>
        ) : (
          <p role="status">No task start was recorded.</p>
        )}
      </section>
      <div className="grid min-w-0 items-start gap-4 xl:grid-cols-2">
        <RunRecalls
          evidence={run.recalls}
          context={context}
          source={run.source_id}
        />
        <section className="entry border-t-2 border-t-indigo-500">
          <h2>Recorded model context</h2>
          {context && contextContent ? (
            <ObservedContent
              scope={{
                source: run.source_id,
                event: context.event_id,
                read,
                summaries: context.contents,
              }}
              summary={contextContent}
              label="Read model context"
            />
          ) : context?.fragment ? (
            <p className="memory-text">{context.fragment}</p>
          ) : (
            <p role="status">No context fragment was captured.</p>
          )}
          {context && (
            <>
              <EventLink source={run.source_id} id={context.event_id}>
                Open context event
              </EventLink>
              <MemorySources
                source={run.source_id}
                event={context.event_id}
                read={read}
              />
            </>
          )}
        </section>
      </div>
      <section className="entry">
        <h2>Recorded task result</h2>
        {result ? (
          <>
            <TaskResultDetails
              result={result}
              scope={{
                source: run.source_id,
                event: result.event_id,
                read,
                summaries: result.contents,
              }}
            />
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
      <details className="border-t border-rule pt-3">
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
    </>
  );
}
