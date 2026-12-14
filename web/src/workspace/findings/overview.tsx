import { useQuery } from "@tanstack/react-query";
import { ClipboardCheck } from "lucide-react";
import { EvidenceLink } from "../../evidence/links";
import { readJournal } from "../../journal/client";
import { findingDetail } from "../../journal/evidence/finding";
import { capturedEvent } from "../../journal/evidence/references";
import { Loading, ReadError } from "../../ui/status";

/** Show a confirmed independent rule violation without inferring what caused it. */
export function FindingOverview({ selection }: { selection: string }) {
  const result = useQuery({
    queryKey: ["findings", selection],
    queryFn: ({ signal }) =>
      readJournal(`findings/${selection}`, findingDetail, signal),
  });

  const item = result.isSuccess ? result.data.finding : undefined;

  return (
    <section className="surface next-action" aria-label="Finding overview">
      {result.isPending && <Loading>Loading Finding…</Loading>}
      {result.isError && <ReadError error={result.error} />}
      {item && (
        <>
          <h2 className="wrap-anywhere">{item.rule_name}</h2>
          <p className="flex items-center gap-2">
            <ClipboardCheck aria-hidden="true" size={17} />
            {result.data?.current
              ? "Independent rule violated"
              : "Historical rule violation"}
          </p>
          <dl className="grid gap-x-4 gap-y-2 text-sm sm:grid-cols-[auto_1fr]">
            <dt className="text-muted">Source</dt>
            <dd className="wrap-anywhere">{item.subject.source_id}</dd>
            <dt className="text-muted">Rule revision</dt>
            <dd>{item.rule.revision}</dd>
            <dt className="text-muted">Journal position</dt>
            <dd>{item.through}</dd>
            <dt className="text-muted">Checked</dt>
            <dd>
              <time dateTime={item.checked_at}>
                {new Date(item.checked_at).toLocaleString()}
              </time>
            </dd>
          </dl>
          <div className="flex flex-wrap gap-x-5 gap-y-2">
            <EvidenceLink reference={{ kind: "check", id: item.check_id }}>
              Open check result
            </EvidenceLink>
            <EvidenceLink
              reference={capturedEvent(
                item.subject.source_id,
                item.subject.event_id,
                item.through,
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
