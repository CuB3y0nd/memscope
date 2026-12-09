import { VersionLink } from "./evidence-links";

/**
 * Show native recall slots in their returned order, preserving duplicates.
 *
 * Show native identities when a hit lacks a verified version. The caller may
 * supply the verified context slot for this exact search.
 */
export function RecallHits({
  hits,
  sentPosition,
}: {
  hits: readonly {
    native_id: string;
    text: string;
    version_id: string | null;
  }[];
  sentPosition?: number | undefined;
}) {
  if (hits.length === 0) return <p>No memories returned.</p>;
  return (
    <ol className="my-2 list-decimal pl-6 [&>li]:wrap-anywhere [&>li]:py-1">
      {hits.map((hit, index) => (
        <li key={index}>
          <div className="whitespace-pre-wrap">{hit.text}</div>
          <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
            {hit.version_id ? (
              <VersionLink id={hit.version_id}>View memory</VersionLink>
            ) : (
              <>
                <small>Original version unverified</small>
                <small className="text-muted">
                  Native ID <code>{hit.native_id}</code>
                </small>
              </>
            )}
            {index === sentPosition && (
              <small className="font-semibold">Sent to the model</small>
            )}
          </div>
        </li>
      ))}
    </ol>
  );
}
