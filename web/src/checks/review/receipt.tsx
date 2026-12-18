import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { EvidenceLink } from "../../evidence/links";
import { readJournal } from "../../journal/client";
import { checkResult, type EventRef } from "../../journal/evidence/check";
import { findingInbox, findingPath } from "../../journal/evidence/finding";
import { ReadError } from "../../ui/status";

const status = {
  violated: "The check found a problem.",
  satisfied: "The memory met this check.",
  inconclusive: "The evidence was inconclusive.",
  not_applicable: "This write was outside the check.",
};

/** Link to a current public finding only if this exact judgment produced it. */
export function ReviewedCheck({
  subject,
  id,
}: {
  subject: EventRef;
  id: string;
}) {
  const result = useQuery({
    queryKey: ["check-result", id],
    queryFn: ({ signal }) =>
      readJournal(`checks/${encodeURIComponent(id)}`, checkResult, signal),
  });
  const findings = useQuery({
    enabled: result.data?.outcome === "violated",
    queryKey: ["write-findings", subject.source_id, subject.event_id],
    queryFn: ({ signal }) =>
      readJournal(
        `findings?${new URLSearchParams(subject)}`,
        findingInbox,
        signal,
      ),
  });
  const current =
    result.data?.outcome === "violated"
      ? findings.data?.findings.find((entry) => entry.check_id === id)
      : undefined;
  return (
    <section
      className="flex flex-wrap items-center gap-3 rounded-md bg-accent-bg px-3 py-2 text-sm"
      role="status"
    >
      {result.data && <strong>{status[result.data.outcome]}</strong>}
      {result.isError && <ReadError error={result.error} />}
      {current && (
        <Link
          to="/workbench"
          search={{ view: "summary", finding: findingPath(current) }}
          className="evidence-link"
        >
          Open finding
        </Link>
      )}
      <EvidenceLink reference={{ kind: "check", id }}>
        Open check result
      </EvidenceLink>
    </section>
  );
}
