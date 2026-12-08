import { VersionLink } from "../../ui/evidence-links";
import type { Operation, OperationWrites } from "./schema";

function Evidence({
  label,
  value,
}: {
  label: string;
  value: Operation["output"];
}) {
  return (
    <div>
      <dt className="font-semibold">{label}</dt>
      <dd className="my-1">
        {"text" in value ? (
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

/** Show the captured extraction inputs, result, and confirmed write links. */
export function OperationDetails({
  operation,
  writes,
}: {
  operation: Operation;
  writes: OperationWrites | undefined;
}) {
  return (
    <>
      <dl className="my-3 space-y-3">
        <Evidence label="New messages" value={operation.inputs.new_messages} />
        <Evidence
          label="Recent messages"
          value={operation.inputs.recent_messages}
        />
        <Evidence
          label="Existing memories"
          value={operation.inputs.existing_memories}
        />
        <Evidence label="Extraction response" value={operation.output} />
      </dl>
      {writes && (
        <section aria-label="Confirmed writes">
          <h2 className="font-semibold">Confirmed writes</h2>
          {writes.writes.length === 0 ? (
            <p>No confirmed writes recorded for this operation.</p>
          ) : (
            <ul className="my-2 space-y-2">
              {writes.writes.map((write) => (
                <li key={write.version_id}>
                  <p className="whitespace-pre-wrap wrap-anywhere">
                    {write.text}
                  </p>
                  <VersionLink id={write.version_id}>
                    Open observed version
                  </VersionLink>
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
