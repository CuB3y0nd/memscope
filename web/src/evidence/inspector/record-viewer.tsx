import { Braces, Clipboard, ListTree } from "lucide-react";
import { useState } from "react";
import { Disclosure } from "../../ui/disclosure";

/** Browse captured JSON without executing it or expanding nested fields upfront. */
export function RecordViewer({
  value,
  original,
}: {
  value: unknown;
  original?: string;
}) {
  const [raw, setRaw] = useState(false);
  const [copied, setCopied] = useState<string>();
  const text = original ?? JSON.stringify(value, null, 2);

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied("Copied");
    } catch {
      setCopied("Could not copy");
    }
  }

  return (
    <section className="record-viewer" aria-label="Journal JSON">
      <div className="record-actions">
        <button
          type="button"
          className="button quiet"
          onClick={() => {
            setRaw(!raw);
          }}
        >
          {raw ? (
            <ListTree size={15} aria-hidden="true" />
          ) : (
            <Braces size={15} aria-hidden="true" />
          )}
          {raw ? "Fields" : "Raw"}
        </button>
        <button
          type="button"
          className="button quiet"
          onClick={() => {
            void copy();
          }}
        >
          <Clipboard size={15} aria-hidden="true" /> Copy JSON
        </button>
        {copied && (
          <span className="text-muted" role="status">
            {copied}
          </span>
        )}
      </div>
      {raw ? (
        <pre className="recorded-text" tabIndex={0}>
          <code>{text}</code>
        </pre>
      ) : (
        <div className="record-fields" tabIndex={0} aria-label="JSON fields">
          <Fields value={value} />
        </div>
      )}
    </section>
  );
}

const pageSize = 40;

function Fields({ value }: { value: unknown }) {
  const [limit, setLimit] = useState(pageSize);
  if (!value || typeof value !== "object") return <Primitive value={value} />;
  const entries: [string, unknown][] = Object.entries(value);
  if (!entries.length) return <span>{Array.isArray(value) ? "[]" : "{}"}</span>;
  return (
    <>
      <ul aria-label="Fields" role="list">
        {entries.slice(0, limit).map(([name, child]) => (
          <li key={name}>
            <Field name={name} value={child} />
          </li>
        ))}
      </ul>
      {entries.length > limit && (
        <button
          type="button"
          className="button quiet"
          onClick={() => {
            setLimit(limit + pageSize);
          }}
        >
          Show more fields
        </button>
      )}
    </>
  );
}

function Field({ name, value }: { name: string; value: unknown }) {
  const [open, setOpen] = useState(false);
  if (!value || typeof value !== "object")
    return (
      <div className="record-leaf">
        <span className="record-key">{name}</span>
        <Primitive value={value} />
      </div>
    );
  const count = Object.keys(value).length;
  const kind = Array.isArray(value) ? "items" : "fields";
  return (
    <Disclosure
      open={open}
      onOpenChange={setOpen}
      label={
        <>
          <span className="record-key">{name}</span>{" "}
          <small>
            {count} {kind}
          </small>
        </>
      }
    >
      {open && (
        <div className="record-nested">
          <Fields value={value} />
        </div>
      )}
    </Disclosure>
  );
}

function Primitive({ value }: { value: unknown }) {
  return (
    <span className="record-value" data-type={typeof value}>
      {value === undefined ? "—" : JSON.stringify(value)}
    </span>
  );
}
