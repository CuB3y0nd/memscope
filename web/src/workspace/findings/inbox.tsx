import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { FileSearch } from "lucide-react";
import { readJournal } from "../../journal/client";
import { findingInbox, findingPath } from "../../journal/evidence/finding";
import { ruleLabel } from "../../rules/approval";
import { Loading, ReadError } from "../../ui/status";
import { findingTitle } from "./subject";

/** Read the same bounded public inbox on the home page and investigation sidebar. */
export function useFindingInbox(available: boolean) {
  return useQuery({
    enabled: available,
    queryKey: ["findings"],
    queryFn: ({ signal }) => readJournal("findings", findingInbox, signal),
  });
}

/** Show the latest public violations and open their exact Finding revisions. */
export function FindingInbox({
  available,
  selection,
}: {
  available: boolean;
  selection: string | undefined;
}) {
  const inbox = useFindingInbox(available);

  return (
    <section className="finding-sidebar" aria-label="Findings">
      <h2>
        <FileSearch aria-hidden="true" size={17} /> Findings
      </h2>
      {available && inbox.isPending && <Loading>Loading Findings…</Loading>}
      {available && inbox.isError && <ReadError error={inbox.error} />}
      {available &&
        inbox.isSuccess &&
        (inbox.data.findings.length === 0 ? (
          <p className="text-muted">No confirmed problems in this scope.</p>
        ) : (
          <>
            <ul className="divide-y divide-rule">
              {inbox.data.findings.map((item) => {
                const path = findingPath(item);
                return (
                  <li key={path} className="py-2">
                    <Link
                      className="block rounded-sm font-medium wrap-anywhere hover:text-accent aria-[current=true]:text-accent"
                      aria-current={path === selection ? "true" : undefined}
                      to="/workspace"
                      search={{ view: "overview", finding: path }}
                    >
                      {findingTitle(item.subject_kind)}
                    </Link>
                    <p className="flex flex-wrap gap-x-2 text-sm text-muted">
                      <span>{ruleLabel(item.rule_name)}</span>
                      <time dateTime={item.checked_at}>
                        {new Date(item.checked_at).toLocaleString()}
                      </time>
                    </p>
                    {item.has_comparison && (
                      <Link
                        className="evidence-link mt-1"
                        to="/workspace"
                        search={{ view: "verification", finding: path }}
                      >
                        View comparison
                      </Link>
                    )}
                  </li>
                );
              })}
            </ul>
            {inbox.data.truncated && (
              <p className="text-muted">
                Showing the most recent confirmed problems.
              </p>
            )}
          </>
        ))}
    </section>
  );
}
