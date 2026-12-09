import { EventLink, VersionLink } from "./evidence-links";

/**
 * Show native recall slots in their returned order, preserving duplicates.
 *
 * Show native identities when a hit lacks a verified version. The caller may
 * supply the verified context slot for this exact search.
 */
export function RecallHits({
  hits,
  modelRequest,
}: {
  hits: readonly {
    native_id: string;
    text: string;
    version_id: string | null;
  }[];
  modelRequest?:
    { source: string; event: string; position: number } | undefined;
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
                <details className="text-sm text-muted">
                  <summary className="cursor-pointer">Record ID</summary>
                  <code>{hit.native_id}</code>
                </details>
              </>
            )}
            {modelRequest?.position === index && (
              <EventLink source={modelRequest.source} id={modelRequest.event}>
                Sent to the model
              </EventLink>
            )}
          </div>
        </li>
      ))}
    </ol>
  );
}
