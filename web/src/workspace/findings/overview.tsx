import { useQuery } from "@tanstack/react-query";
import { ClipboardCheck } from "lucide-react";
import { EvidenceLink } from "../../evidence/links";
import { readJournal } from "../../journal/client";
import { finding } from "../../journal/evidence/finding";
import { capturedEvent } from "../../journal/evidence/references";
import { Loading, ReadError } from "../../ui/status";

/** Show a confirmed independent rule violation without inferring what caused it. */
export function FindingOverview({ selection }: { selection: string }) {
  const result = useQuery({
    queryKey: ["findings", selection],
    queryFn: ({ signal }) =>
      readJournal(`findings/${selection}`, finding, signal),
  });

  return (
    <section className="surface next-action" aria-label="Finding overview">
      {result.isPending && <Loading>Loading Finding…</Loading>}
      {result.isError && <ReadError error={result.error} />}
      {result.isSuccess && (
        <>
          <h2 className="wrap-anywhere">{result.data.rule_name}</h2>
          <p className="flex items-center gap-2">
            <ClipboardCheck aria-hidden="true" size={17} />
            Independent rule violated
          </p>
          <dl className="grid gap-x-4 gap-y-2 text-sm sm:grid-cols-[auto_1fr]">
            <dt className="text-muted">Source</dt>
            <dd className="wrap-anywhere">{result.data.subject.source_id}</dd>
            <dt className="text-muted">Rule revision</dt>
            <dd>{result.data.rule.revision}</dd>
            <dt className="text-muted">Journal position</dt>
            <dd>{result.data.through}</dd>
            <dt className="text-muted">Checked</dt>
            <dd>
              <time dateTime={result.data.checked_at}>
                {new Date(result.data.checked_at).toLocaleString()}
              </time>
            </dd>
          </dl>
          <div className="flex flex-wrap gap-x-5 gap-y-2">
            <EvidenceLink
              reference={{ kind: "check", id: result.data.check_id }}
            >
              Open check result
            </EvidenceLink>
            <EvidenceLink
              reference={capturedEvent(
                result.data.subject.source_id,
                result.data.subject.event_id,
                result.data.through,
              )}
            >
              Open observed event
            </EvidenceLink>
          </div>
        </>
      )}
    </section>
  );
}
