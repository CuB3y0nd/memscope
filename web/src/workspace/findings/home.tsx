import { Link } from "@tanstack/react-router";
import { Activity, Search } from "lucide-react";
import { useState, type Ref } from "react";
import { EvidenceLookup } from "../../evidence/lookup";
import { findingPath } from "../../journal/evidence/finding";
import { ruleLabel } from "../../rules/approval";
import { Loading, ReadError } from "../../ui/status";
import { useFindingInbox } from "./inbox";
import { findingTitle } from "./subject";

const checkedTime: Intl.DateTimeFormatOptions = {
  dateStyle: "medium",
  timeStyle: "short",
};

/** Lead with public findings while keeping memory lookup available without a finding. */
export function FindingsHome({
  available,
  error,
  heading,
}: {
  available: boolean | undefined;
  error: Error | null;
  heading: Ref<HTMLHeadingElement>;
}) {
  const inbox = useFindingInbox(available === true);
  const [query, setQuery] = useState("");
  const [rule, setRule] = useState("");
  const [searchOpen, setSearchOpen] = useState(false);
  const items = inbox.data?.findings ?? [];
  const rules = [...new Set(items.map((item) => item.rule_name))].sort();
  const activeRule = rules.includes(rule) ? rule : "";
  const filter = query.trim().toLowerCase();
  const matching = items.filter(
    (item) =>
      (!activeRule || item.rule_name === activeRule) &&
      (findingTitle(item.subject_kind).toLowerCase().includes(filter) ||
        ruleLabel(item.rule_name).toLowerCase().includes(filter)),
  );

  return (
    <section className="findings-home" aria-labelledby="findings-title">
      <div className="findings-home-header">
        <h1 id="findings-title" ref={heading} tabIndex={-1}>
          Findings
        </h1>
        <div className="findings-home-actions">
          <Link
            className="button quiet"
            to="/workspace"
            search={{ view: "evidence" }}
          >
            <Activity size={16} aria-hidden="true" /> Browse activity
          </Link>
          <button
            type="button"
            className="button"
            aria-expanded={searchOpen}
            aria-controls="home-memory-search"
            onClick={() => {
              setSearchOpen(!searchOpen);
            }}
          >
            <Search size={16} aria-hidden="true" />{" "}
            {searchOpen ? "Close memory search" : "Search memory"}
          </button>
        </div>
      </div>
      <div
        id="home-memory-search"
        className="findings-home-lookup"
        hidden={!searchOpen}
      >
        <EvidenceLookup fallbackView="overview" />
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
          <div className="findings-home-filters">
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
            <div className="findings-home-table">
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
                          <div className="finding-home-links">
                            <Link
                              className="finding-open"
                              to="/workspace"
                              search={{ view: "overview", finding }}
                            >
                              {findingTitle(item.subject_kind)}
                            </Link>
                            {item.has_comparison && (
                              <Link
                                className="evidence-link"
                                to="/workspace"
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
