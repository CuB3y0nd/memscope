import type { ContentScope } from "../journal/content";
import type { TaskResult } from "../journal/schema";
import { ObservedContent } from "./observed-content";

/** Show the observed outcome and any additional result evidence. */
export function TaskResultDetails({
  result,
  scope,
}: {
  result: TaskResult;
  scope: ContentScope;
}) {
  const output = scope.summaries?.find(({ field }) => field === "task_output");
  return (
    <>
      <dl className="evidence">
        <div>
          <dt>Outcome</dt>
          <dd className="capitalize">{result.outcome}</dd>
        </div>
        {result.model !== null && (
          <div>
            <dt>Recorded model</dt>
            <dd>{result.model}</dd>
          </div>
        )}
      </dl>
      {output ? (
        <ObservedContent
          scope={scope}
          summary={output}
          label="Read task output"
        />
      ) : result.output !== null ? (
        <pre className="memory-text">
          <code>{JSON.stringify(result.output, null, 2)}</code>
        </pre>
      ) : (
        <p>No task output was captured.</p>
      )}
    </>
  );
}
