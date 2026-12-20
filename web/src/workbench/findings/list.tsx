import { Link } from "@tanstack/react-router";
import { CalendarDays, Search } from "lucide-react";
import { useState } from "react";
import { checkLabel } from "../../checks/approval";
import { ReviewLink } from "../../checks/pending/link";
import type { ReviewPage } from "../../checks/pending/queue";
import { findingPath } from "../../journal/evidence/finding";
import { ReadError } from "../../ui/status";
import { useFindingInbox } from "./inbox";
import { statusGroups, useFindingStages } from "./status";
import { findingHeadline } from "./title";

const checkedTime: Intl.DateTimeFormatOptions = {
  dateStyle: "medium",
  timeStyle: "short",
};

const ageLimits: Record<string, number> = {
  day: 86_400_000,
  week: 604_800_000,
};

/** Browse current findings with status derived from their authorized workflow evidence. */
export function FindingList({
  queue,
  available,
  error,
}: {
  queue: ReviewPage | undefined;
  available: boolean | undefined;
  error: Error | null;
}) {
  const inbox = useFindingInbox(available === true);
  const [query, setQuery] = useState("");
  const [check, setCheck] = useState("");
  const [status, setStatus] = useState("");
  const [range, setRange] = useState("");
  const [now] = useState(Date.now);
  const items = inbox.data?.findings ?? [];
  const checks = [...new Set(items.map((item) => item.check_name))].sort();
  const needle = query.trim().toLowerCase();
  const candidates = items.filter(
    (item) =>
      (!check || item.check_name === check) &&
      (!range ||
        now - Date.parse(item.checked_at) <= (ageLimits[range] ?? 0)) &&
      [
        findingHeadline(item.subject_kind, item.summary),
        checkLabel(item.check_name),
      ].some((value) => value.toLowerCase().includes(needle)),
  );
  const matches = useFindingStages(candidates).filter(
    ({ stage }) => !status || stage.group === status,
  );
  const filtered = Boolean(needle || check || status || range);

  return (
    <section className="findings" aria-label="Findings">
      <ReviewLink page={queue} />
      {error && <ReadError error={error} />}
      {available === false && (
        <p className="text-muted">Independent Findings are unavailable.</p>
      )}
      {inbox.isError && <ReadError error={inbox.error} />}
      {inbox.isSuccess && items.length === 0 && (
        <p className="text-muted">No confirmed findings yet.</p>
      )}
      {inbox.isSuccess && items.length > 0 && (
        <>
          <div className="findings-filters">
            <label className="finding-search">
              <Search size={16} aria-hidden="true" />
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
            <label className="finding-filter">
              <CalendarDays size={15} aria-hidden="true" />
              <span className="sr-only">Filter by date range</span>
              <select
                className="button"
                value={range}
                onChange={(event) => {
                  setRange(event.currentTarget.value);
                }}
              >
                <option value="">Any date</option>
                <option value="day">Last 24 hours</option>
                <option value="week">Last 7 days</option>
              </select>
            </label>
            <label>
              <span className="sr-only">Filter by status</span>
              <select
                className="button"
                value={status}
                onChange={(event) => {
                  setStatus(event.currentTarget.value);
                }}
              >
                <option value="">All statuses</option>
                {Object.entries(statusGroups).map(([key, label]) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span className="sr-only">Filter by check</span>
              <select
                className="button"
                value={check}
                onChange={(event) => {
                  setCheck(event.currentTarget.value);
                }}
              >
                <option value="">All check types</option>
                {checks.map((name) => (
                  <option key={name} value={name}>
                    {checkLabel(name)}
                  </option>
                ))}
              </select>
            </label>
            {filtered && (
              <button
                className="button quiet"
                type="button"
                onClick={() => {
                  setQuery("");
                  setCheck("");
                  setStatus("");
                  setRange("");
                }}
              >
                Clear filters
              </button>
            )}
          </div>
          {matches.length === 0 ? (
            <p role="status" className="text-muted">
              No findings match these filters.
            </p>
          ) : (
            <div className="findings-table">
              <table aria-label="Confirmed findings">
                <colgroup>
                  <col className="finding-title-col" />
                  <col className="finding-status-col" />
                  <col className="finding-type-col" />
                  <col className="finding-time-col" />
                </colgroup>
                <thead className="sr-only">
                  <tr>
                    <th scope="col">Finding</th>
                    <th scope="col">Status</th>
                    <th scope="col">Check type</th>
                    <th scope="col">Last checked</th>
                  </tr>
                </thead>
                <tbody>
                  {matches.map(({ item, stage }) => {
                    const finding = findingPath(item);
                    const title = findingHeadline(
                      item.subject_kind,
                      item.summary,
                    );
                    return (
                      <tr key={finding}>
                        <td className="finding-name">
                          <Link
                            className="finding-open"
                            to="/findings"
                            search={{ finding }}
                          >
                            {title}
                          </Link>
                        </td>
                        <td className="finding-status">
                          {item.has_comparison ? (
                            <Link
                              to="/findings"
                              search={{ finding, view: "verification" }}
                              className="finding-stage"
                              data-stage={stage.group}
                              aria-label={`${stage.label}: open comparison for ${title}`}
                            >
                              {stage.label}
                            </Link>
                          ) : (
                            <span
                              className="finding-stage"
                              data-stage={stage.group}
                            >
                              {stage.label}
                            </span>
                          )}
                        </td>
                        <td className="finding-type">
                          {checkLabel(item.check_name)}
                        </td>
                        <td className="finding-time">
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
              Search and filters cover the most recent {items.length} findings.
            </p>
          )}
        </>
      )}
    </section>
  );
}
