import { SelectField } from "../../ui/select-field";
import { Link } from "@tanstack/react-router";
import { CalendarDays, Search } from "lucide-react";
import { useState } from "react";
import { ReviewLink } from "../../checks/pending/link";
import type { ReviewPage } from "../../checks/pending/queue";
import { findingPath } from "../../journal/evidence/finding";
import { ReadError } from "../../ui/status";
import { subjectKey, useFindingInbox } from "../../evidence/finding-inbox";
import { statusGroups, useFindingStages } from "./status";
import { FindingConcernTag } from "../../evidence/finding-concern-tag";
import { findingHeadline, findingLabel } from "../../evidence/finding-title";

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
      [findingHeadline(item.subject_kind, item.summary), item.check_name].some(
        (value) => value.toLowerCase().includes(needle),
      ),
  );
  const matches = useFindingStages(candidates).filter(
    ({ stage }) => !status || stage.group === status,
  );
  const groups = new Map<string, typeof matches>();
  for (const match of matches) {
    const { item } = match;
    const key =
      item.subject_kind === "mutation"
        ? subjectKey(item.subject.source_id, item.subject.event_id)
        : findingPath(item);
    const group = groups.get(key);
    if (group) group.push(match);
    else groups.set(key, [match]);
  }
  const showFilters = inbox.isSuccess && items.length > 0;

  return (
    <section className="findings" aria-label="Findings">
      {!showFilters && <ReviewLink page={queue} />}
      {error && <ReadError error={error} />}
      {available === false && (
        <p className="text-muted">Independent Findings are unavailable.</p>
      )}
      {inbox.isError && <ReadError error={inbox.error} />}
      {inbox.isSuccess && items.length === 0 && (
        <p className="text-muted">No findings yet.</p>
      )}
      {showFilters && (
        <div className="surface">
          <div className="list-toolbar findings-filters">
            <label className="search-field">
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
            <SelectField
              label="Filter by date range"
              icon={<CalendarDays size={15} aria-hidden="true" />}
              value={range}
              onValueChange={setRange}
              options={[
                { value: "", label: "Any date" },
                { value: "day", label: "Last 24 hours" },
                { value: "week", label: "Last 7 days" },
              ]}
            />
            <SelectField
              label="Filter by status"
              value={status}
              onValueChange={setStatus}
              options={[
                { value: "", label: "All statuses" },
                ...Object.entries(statusGroups).map(([value, label]) => ({
                  value,
                  label,
                })),
              ]}
            />
            <SelectField
              label="Filter by check"
              value={check}
              onValueChange={setCheck}
              options={[
                { value: "", label: "All checks" },
                ...checks.map((name) => ({
                  value: name,
                  label: name,
                })),
              ]}
            />
            <ReviewLink page={queue} />
          </div>
          {matches.length === 0 ? (
            <p role="status" className="section-body text-muted">
              No findings match these filters.
            </p>
          ) : (
            <div className="findings-table">
              <table aria-label="Findings">
                <colgroup>
                  <col />
                  <col className="finding-status-col" />
                  <col className="finding-time-col" />
                </colgroup>
                <thead className="sr-only">
                  <tr>
                    <th scope="col">Finding</th>
                    <th scope="col">Status</th>
                    <th scope="col">Last checked</th>
                  </tr>
                </thead>
                {[...groups].map(([key, group]) => (
                  <tbody key={key}>
                    {group.length > 1 && (
                      <tr className="finding-group-heading">
                        <th scope="rowgroup" colSpan={3}>
                          {group.length} Findings on the Same Write
                        </th>
                      </tr>
                    )}
                    {group.map(({ item, stage }) => {
                      const finding = findingPath(item);
                      const { title, concerns } = findingLabel(
                        item.subject_kind,
                        item.summary,
                      );
                      return (
                        <tr key={finding}>
                          <td className="finding-name">
                            <Link
                              className="finding-open record-preview"
                              to="/findings"
                              search={{ finding }}
                            >
                              {title}
                            </Link>
                            <div className="finding-type flex min-w-0 items-center gap-x-2 gap-y-1 flex-wrap">
                              <span className="record-preview">
                                {item.check_name}
                              </span>
                              <FindingConcernTag count={concerns} />
                            </div>
                          </td>
                          <td className="finding-status">
                            {item.has_comparison ? (
                              <Link
                                to="/findings"
                                search={{ finding }}
                                hash="repair-tests"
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
                ))}
              </table>
            </div>
          )}
          {inbox.data.truncated && (
            <p className="section-foot text-sm text-muted">
              Search and filters cover the most recent {items.length} findings.
            </p>
          )}
        </div>
      )}
    </section>
  );
}
