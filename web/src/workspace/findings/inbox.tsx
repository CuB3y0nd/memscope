import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { FileSearch } from "lucide-react";
import { readJournal } from "../../journal/client";
import { findingInbox, findingPath } from "../../journal/evidence/finding";
import { Loading, ReadError } from "../../ui/status";

/** Show the latest public violations and open their exact Finding revisions. */
export function FindingInbox({
  available,
  selection,
}: {
  available: boolean;
  selection: string | undefined;
}) {
  const inbox = useQuery({
    enabled: available,
    queryKey: ["findings"],
    queryFn: ({ signal }) => readJournal("findings", findingInbox, signal),
  });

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
          <p className="text-muted">No visible findings in this scope.</p>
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
                      {item.rule_name}
                    </Link>
                    <time
                      className="text-sm text-muted"
                      dateTime={item.checked_at}
                    >
                      {new Date(item.checked_at).toLocaleString()}
                    </time>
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
