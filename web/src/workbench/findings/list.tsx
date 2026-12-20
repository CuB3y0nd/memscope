import type { ReviewPage } from "../../checks/pending/queue";
import { ReviewLink } from "../../checks/pending/link";
import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { readJournal } from "../../journal/client";
import { findingInbox, findingPath } from "../../journal/evidence/finding";
import { checkLabel } from "../../checks/approval";
import { Loading, ReadError } from "../../ui/status";
import { findingHeadline } from "./title";

const checkedTime: Intl.DateTimeFormatOptions = {
  dateStyle: "medium",
  timeStyle: "short",
};

/** List confirmed findings and link to their exact investigations. */
export function FindingList({
  queue,
  available,
  error,
}: {
  queue: ReviewPage | undefined;
  available: boolean | undefined;
  error: Error | null;
}) {
  const inbox = useQuery({
    enabled: available === true,
    queryKey: ["findings"],
    queryFn: ({ signal }) => readJournal("findings", findingInbox, signal),
  });
  const [query, setQuery] = useState("");
  const [check, setCheck] = useState("");
  const items = inbox.data?.findings ?? [];
  const checks = [...new Set(items.map((item) => item.check_name))].sort();
  const activeCheck = checks.includes(check) ? check : "";
  const filter = query.trim().toLowerCase();
  const matching = items.filter(
    (item) =>
      (!activeCheck || item.check_name === activeCheck) &&
      [
        item.summary ?? findingHeadline(item.subject_kind, null),
        checkLabel(item.check_name),
      ].some((text) => text.toLowerCase().includes(filter)),
  );

  return (
    <section className="findings" aria-labelledby="findings-title">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="findings-title">Findings</h2>
        <ReviewLink page={queue} />
      </div>
      {error && <ReadError error={error} />}
      {!error && available === undefined && (
        <Loading>Checking availability…</Loading>
      )}
      {available === false && (
        <p className="text-muted">Independent Findings are unavailable.</p>
      )}
      {available && inbox.isPending && <Loading>Loading findings…</Loading>}
      {available && inbox.isError && <ReadError error={inbox.error} />}
      {available && inbox.isSuccess && items.length === 0 && (
        <p className="text-muted">No confirmed problems in this scope.</p>
      )}
      {available && inbox.isSuccess && items.length > 0 && (
        <>
          <div className="findings-filters">
            <label className="field">
              <span className="sr-only">Search findings</span>
              <input
                type="search"
                placeholder="Search findings"
                value={query}
                onChange={(event) => {
                  setQuery(event.currentTarget.value);
                }}
              />
            </label>
            <label className="field">
              <span className="sr-only">Filter by check</span>
              <select
                value={activeCheck}
                onChange={(event) => {
                  setCheck(event.currentTarget.value);
                }}
              >
                <option value="">All checks</option>
                {checks.map((name) => (
                  <option key={name} value={name}>
                    {checkLabel(name)}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <p className="text-xs text-muted">
            {matching.length} of {items.length} findings in this Journal
          </p>
          {matching.length === 0 ? (
            <p role="status" className="text-muted">
              No listed findings match these filters.
            </p>
          ) : (
            <div className="findings-table">
              <table aria-label="Confirmed findings">
                <thead>
                  <tr>
                    <th scope="col">Finding</th>
                    <th scope="col">Check</th>
                    <th scope="col">Last checked</th>
                  </tr>
                </thead>
                <tbody>
                  {matching.map((item) => {
                    const finding = findingPath(item);
                    return (
                      <tr key={finding}>
                        <td>
                          <div className="finding-links">
                            <Link
                              className="finding-open"
                              to="/workbench"
                              search={{ finding }}
                            >
                              {findingHeadline(item.subject_kind, item.summary)}
                            </Link>
                            {item.has_comparison && (
                              <Link
                                className="evidence-link"
                                to="/workbench"
                                search={{ view: "verification", finding }}
                              >
                                View comparison
                              </Link>
                            )}
                          </div>
                        </td>
                        <td>{checkLabel(item.check_name)}</td>
                        <td>
                          <time dateTime={item.checked_at}>
                            {new Date(item.checked_at).toLocaleString(
                              undefined,
                              checkedTime,
                            )}
                          </time>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          {inbox.data.truncated && (
            <p className="text-sm text-muted">
              Showing the most recent confirmed problems.
            </p>
          )}
        </>
      )}
    </section>
  );
}
