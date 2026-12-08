import type { TaskResult } from "../journal/schema";

/** Show the observed outcome and any additional result evidence. */
export function TaskResultDetails({ result }: { result: TaskResult }) {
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
      {result.output !== null ? (
        <pre className="memory-text">
          <code>{JSON.stringify(result.output, null, 2)}</code>
        </pre>
      ) : (
        <p>No task output was captured.</p>
      )}
    </>
  );
}
