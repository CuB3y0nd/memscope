import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { readJournal } from "../../journal/client";
import { findingInbox, findingPath } from "../../journal/evidence/finding";
import { ruleLabel } from "../../rules/approval";
import { Loading, ReadError } from "../../ui/status";
import { findingHeadline } from "./subject";

const checkedTime: Intl.DateTimeFormatOptions = {
  dateStyle: "medium",
  timeStyle: "short",
};

/** List confirmed findings and link to their exact investigations. */
export function FindingList({
  available,
  error,
}: {
  available: boolean | undefined;
  error: Error | null;
}) {
  const inbox = useQuery({
    enabled: available === true,
    queryKey: ["findings"],
    queryFn: ({ signal }) => readJournal("findings", findingInbox, signal),
  });
  const [query, setQuery] = useState("");
  const [rule, setRule] = useState("");
  const items = inbox.data?.findings ?? [];
  const rules = [...new Set(items.map((item) => item.rule_name))].sort();
  const activeRule = rules.includes(rule) ? rule : "";
  const filter = query.trim().toLowerCase();
  const matching = items.filter(
    (item) =>
      (!activeRule || item.rule_name === activeRule) &&
      [
        findingHeadline(item.subject_kind, item.summary),
        ruleLabel(item.rule_name),
      ].some((text) => text.toLowerCase().includes(filter)),
  );

  return (
    <section className="findings" aria-labelledby="findings-title">
      <h2 id="findings-title">Findings</h2>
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
              <span className="sr-only">Filter by rule</span>
              <select
                value={activeRule}
                onChange={(event) => {
                  setRule(event.currentTarget.value);
                }}
              >
                <option value="">All rules</option>
                {rules.map((name) => (
                  <option key={name} value={name}>
                    {ruleLabel(name)}
                  </option>
                ))}
              </select>
            </label>
          </div>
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
                    <th scope="col">Rule</th>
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
                        <td>{ruleLabel(item.rule_name)}</td>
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
