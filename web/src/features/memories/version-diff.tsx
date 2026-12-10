import { useEffect, useState } from "react";
import type { JournalReader } from "../../journal/client";
import { EventLink, VersionLink } from "../../ui/evidence-links";
import { versionDiff, type VersionDiff } from "./schema";

type LoadedDiff = {
  key: string;
  diff?: VersionDiff;
  error?: string;
};

const segmentPresentation = {
  unchanged: { label: "Unchanged text", prefix: "  ", className: "" },
  removed: {
    label: "Removed text",
    prefix: "- ",
    className: "bg-[#f8e7e1] text-[#762f22]",
  },
  added: {
    label: "Added text",
    prefix: "+ ",
    className: "bg-[#e3f1e8] text-[#185439]",
  },
} as const;

/** Compare an exact version with its verified predecessor. */
export function PreviousVersionDiff({
  before,
  after,
  read,
}: {
  before: string;
  after: string;
  read: JournalReader;
}) {
  const key = `${before}/${after}`;
  const [loaded, setLoaded] = useState<LoadedDiff>();
  useEffect(() => {
    const controller = new AbortController();
    read(
      `memory-versions/${encodeURIComponent(before)}/diff/${encodeURIComponent(after)}`,
      controller.signal,
    )
      .then((body) => {
        if (!controller.signal.aborted)
          setLoaded({ key, diff: versionDiff.parse(body) });
      })
      .catch((cause: unknown) => {
        if (!controller.signal.aborted)
          setLoaded({
            key,
            error:
              cause instanceof Error
                ? cause.message
                : "The Journal could not compare these versions.",
          });
      });
    return () => {
      controller.abort();
    };
  }, [after, before, key, read]);

  const current = loaded?.key === key ? loaded : undefined;
  const diff = current?.diff;
  return (
    <section className="entry" aria-labelledby="version-comparison-title">
      <h2 id="version-comparison-title">Compare with previous version</h2>
      {!current && <p role="status">Comparing recorded versions…</p>}
      {current?.error && (
        <p className="text-[#953e27]" role="alert">
          {current.error}
        </p>
      )}
      {diff && (
        <>
          <div className="flex flex-wrap gap-x-5 gap-y-2">
            <VersionLink id={diff.before.version_id}>
              View before version
            </VersionLink>
            <VersionLink id={diff.after.version_id}>
              View after version
            </VersionLink>
            <EventLink
              source={diff.before.source_id}
              id={diff.before.captured_by}
            >
              View before capture
            </EventLink>
            <EventLink
              source={diff.after.source_id}
              id={diff.after.captured_by}
            >
              View after capture
            </EventLink>
          </div>
          <h3 className="mt-4">Retained text</h3>
          {!diff.text.changed ? (
            <p role="status">Text unchanged.</p>
          ) : (
            <div className="mt-2 overflow-hidden rounded border border-rule">
              {diff.text.segments.map((segment, index) => {
                const presentation = segmentPresentation[segment.status];
                return (
                  <pre
                    key={index}
                    aria-label={presentation.label}
                    className={`m-0 px-3 py-1 whitespace-pre-wrap ${presentation.className}`}
                  >
                    {presentation.prefix}
                    {segment.text}
                  </pre>
                );
              })}
            </div>
          )}
          <h3 className="mt-4">Native record times</h3>
          <table className="mt-2 w-full text-left text-sm">
            <thead>
              <tr>
                <th scope="col">Attribute</th>
                <th scope="col">Before</th>
                <th scope="col">After</th>
              </tr>
            </thead>
            <tbody>
              {(
                [
                  ["Creation time", diff.native_times.created_at],
                  ["Modification time", diff.native_times.updated_at],
                ] as const
              ).map(([label, value]) => (
                <tr key={label}>
                  <th scope="row">{label}</th>
                  <td>{value.before ?? "Not recorded"}</td>
                  <td>{value.after ?? "Not recorded"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-3 text-sm text-muted">
            This compares only the selected observations. It does not establish
            native operation order or current state.
          </p>
        </>
      )}
    </section>
  );
}
