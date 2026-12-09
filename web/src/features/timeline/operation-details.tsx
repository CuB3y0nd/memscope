import type { ContentScope, ContentSummary } from "../../journal/content";
import { VersionLink } from "../../ui/evidence-links";
import { ObservedContent } from "../../ui/observed-content";
import type { Operation, OperationWrites } from "./schema";

function Evidence({
  label,
  value,
  field,
  scope,
}: {
  label: string;
  value: Operation["output"];
  field: ContentSummary["field"];
  scope: ContentScope;
}) {
  const summary = scope.summaries?.find((content) => content.field === field);
  return (
    <div>
      <dt className="text-sm font-medium text-muted">{label}</dt>
      <dd className="my-1">
        {summary ? (
          <ObservedContent
            scope={scope}
            summary={summary}
            label={`Read ${label.toLowerCase()}`}
          />
        ) : "text" in value ? (
          <>
            {value.text ? (
              <pre
                aria-label={label}
                className="max-h-80 overflow-auto rounded border border-rule bg-canvas px-3 py-2 font-mono text-sm leading-relaxed whitespace-pre-wrap wrap-anywhere focus-visible:outline-2 focus-visible:outline-link"
                tabIndex={0}
              >
                <code>{value.text}</code>
              </pre>
            ) : (
              <small>Empty</small>
            )}
            {value.status === "truncated" && <small>Truncated</small>}
          </>
        ) : (
          <small>
            {value.status === "not_captured" ? "Not captured" : "Unavailable"}
          </small>
        )}
      </dd>
    </div>
  );
}

/**
 * Show what the backend received and returned during an extraction.
 *
 * Capture statuses explain absent or partial text. Confirmed writes come
 * from the separate Journal links associated with the operation.
 */
export function OperationDetails({
  operation,
  writes,
  scope,
}: {
  operation: Operation;
  writes: OperationWrites | undefined;
  scope: ContentScope;
}) {
  return (
    <>
      <section className="mt-4 border-t border-rule pt-3">
        <h3 className="mb-2 text-lg font-semibold">Extraction inputs</h3>
        <dl className="space-y-3">
          <Evidence
            label="New messages"
            value={operation.inputs.new_messages}
            field="extraction_new_messages"
            scope={scope}
          />
          <Evidence
            label="Recent messages"
            value={operation.inputs.recent_messages}
            field="extraction_recent_messages"
            scope={scope}
          />
          <Evidence
            label="Existing memories"
            value={operation.inputs.existing_memories}
            field="extraction_existing_memories"
            scope={scope}
          />
        </dl>
      </section>
      <section className="mt-4 border-t border-rule pt-3">
        <h3 className="mb-2 text-lg font-semibold">Extraction response</h3>
        <dl>
          <Evidence
            label="Response text"
            value={operation.output}
            field="extraction_response"
            scope={scope}
          />
        </dl>
      </section>
      {writes && (
        <section
          aria-label="Confirmed writes"
          className="mt-4 border-t border-rule pt-3"
        >
          <h3 className="text-lg font-semibold">Confirmed writes</h3>
          {writes.writes.length === 0 ? (
            <p>No confirmed writes recorded for this operation.</p>
          ) : (
            <ul className="my-2 space-y-2 border-s-2 border-emerald-300 ps-3">
              {writes.writes.map((write) => (
                <li key={write.version_id}>
                  <p className="whitespace-pre-wrap wrap-anywhere">
                    {write.text}
                  </p>
                  <VersionLink id={write.version_id}>View memory</VersionLink>
                </li>
              ))}
            </ul>
          )}
          {writes.truncated && <p>Showing the first 20 confirmed writes.</p>}
        </section>
      )}
    </>
  );
}
