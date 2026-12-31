import { SelectField } from "../../ui/select-field";
import { useInfiniteQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { CalendarDays, Search } from "lucide-react";
import { useState } from "react";
import { ReviewLink } from "../../checks/pending/link";
import type { ReviewPage } from "../../checks/pending/queue";
import { readJournal } from "../../journal/client";
import { findingPage, findingPath } from "../../journal/evidence/finding";
import { ReadError } from "../../ui/status";
import { subjectKey } from "../../evidence/finding-inbox";
import { statusGroups, useFindingStages } from "./status";
import { FindingConcernTag } from "../../evidence/finding-concern-tag";
import { findingLabel, inconclusiveTitle } from "../../evidence/finding-title";

const checkedTime: Intl.DateTimeFormatOptions = {
  dateStyle: "medium",
  timeStyle: "short",
};

const ageLimits: Record<string, number> = {
  day: 86_400_000,
  week: 604_800_000,
};

const inconclusive = {
  label: "Check inconclusive",
  group: "inconclusive",
} as const;

/** Browse confirmed Findings and inconclusive checks from the same current queue. */
export function FindingList({
  queue,
  available,
  error,
}: {
  queue: ReviewPage | undefined;
  available: boolean | undefined;
  error: Error | null;
}) {
  const navigate = useNavigate({ from: "/findings" });
  const inbox = useInfiniteQuery({
    enabled: available === true,
    queryKey: ["findings", "inbox"],
    initialPageParam: "",
    queryFn: ({ signal, pageParam }) =>
      readJournal(
        "findings/inbox" +
          (pageParam
            ? "?" + new URLSearchParams({ after: pageParam }).toString()
            : ""),
        findingPage,
        signal,
      ),
    getNextPageParam: (page) => page.next,
  });
  const [query, setQuery] = useState("");
  const [check, setCheck] = useState("");
  const [status, setStatus] = useState("");
  const [range, setRange] = useState("");
  const [now] = useState(Date.now);
  const items = (inbox.data?.pages.flatMap((page) => page.items) ?? []).map(
    (item) => {
      if (item.kind === "inconclusive") {
        const { check_id, check_name, checked_at } = item.check;
        return {
          item,
          id: check_id,
          checkName: check_name,
          date: checked_at,
          title: inconclusiveTitle(item.check),
          concerns: 0,
        };
      }
      const { check_id, check_name, checked_at, subject_kind, summary } =
        item.entry;
      const label = findingLabel(subject_kind, summary);
      return {
        item,
        id: check_id,
        checkName: check_name,
        date: checked_at,
        ...label,
      };
    },
  );
  const checks = [...new Set(items.map((item) => item.checkName))].sort();
  const pending = queue && {
    ...queue,
    items: queue.items.filter((item) => item.check_id === null),
  };
  const needle = query.trim().toLowerCase();
  const candidates = items.filter(
    ({ item, checkName, date, title }) =>
      (!check || checkName === check) &&
      (!range || now - Date.parse(date) <= (ageLimits[range] ?? 0)) &&
      [
        title,
        checkName,
        item.kind === "inconclusive" ? (item.preview ?? "") : "",
      ].some((value) => value.toLowerCase().includes(needle)),
  );
  const stages = useFindingStages(
    candidates.flatMap(({ item }) =>
      item.kind === "violation" ? [item.entry] : [],
    ),
  );
  const workflow = new Map(
    stages.map(({ item, stage }) => [item.check_id, stage]),
  );
  const matches = candidates.flatMap((row) => {
    const stage =
      row.item.kind === "inconclusive" ? inconclusive : workflow.get(row.id);
    if (
      !stage ||
      (status &&
        status !== stage.group &&
        !(status === "violated" && row.item.kind === "violation"))
    )
      return [];
    return [{ ...row, stage }];
  });
  const groups = new Map<string, typeof matches>();
  for (const match of matches) {
    const { item } = match;
    const write =
      item.kind === "violation" && item.entry.subject_kind === "mutation"
        ? item.entry.subject
        : undefined;
    const key = write ? subjectKey(write.source_id, write.event_id) : match.id;
    const group = groups.get(key);
    if (group) group.push(match);
    else groups.set(key, [match]);
  }
  const showFilters = available === true && items.length > 0;

  return (
    <section className="findings" aria-label="Findings">
      {!showFilters && <ReviewLink page={pending} />}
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
                { value: "violated", label: "Confirmed violation" },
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
            <ReviewLink page={pending} />
          </div>
          {matches.length === 0 ? (
            <p role="status" className="section-body text-muted">
              {inbox.hasNextPage
                ? "No matches in the checks loaded so far."
                : "No findings match these filters."}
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
                    {group.map(
                      ({
                        item,
                        stage,
                        id,
                        title,
                        concerns,
                        checkName,
                        date,
                      }) => {
                        const finding =
                          item.kind === "violation"
                            ? findingPath(item.entry)
                            : undefined;
                        return (
                          <tr key={id}>
                            <td className="finding-name">
                              <div className="finding-title-line">
                                {finding ? (
                                  <Link
                                    className="finding-open record-preview"
                                    to="/findings"
                                    search={{ finding }}
                                  >
                                    {title}
                                  </Link>
                                ) : (
                                  <>
                                    <span className="record-preview font-medium">
                                      {title}
                                    </span>
                                    <button
                                      type="button"
                                      className="button quiet min-h-0 shrink-0 px-2 py-1 text-xs"
                                      aria-label={`Inspect ${title}`}
                                      onClick={() =>
                                        void navigate({
                                          search: { kind: "check", id },
                                        })
                                      }
                                    >
                                      Inspect
                                    </button>
                                  </>
                                )}
                                <FindingConcernTag count={concerns} />
                              </div>
                              {checkName !== title && (
                                <span className="finding-type record-preview">
                                  {checkName}
                                </span>
                              )}
                            </td>
                            <td className="finding-status">
                              {item.kind === "violation" &&
                              item.entry.has_comparison ? (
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
                              <time dateTime={date}>
                                {new Date(date).toLocaleString(
                                  undefined,
                                  checkedTime,
                                )}
                              </time>
                            </td>
                          </tr>
                        );
                      },
                    )}
                  </tbody>
                ))}
              </table>
            </div>
          )}
          {inbox.hasNextPage && (
            <div className="section-foot">
              <button
                type="button"
                className="button quiet"
                disabled={inbox.isFetchingNextPage}
                onClick={() => {
                  void inbox.fetchNextPage();
                }}
              >
                {inbox.isFetchingNextPage ? "Loading…" : "More results"}
              </button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
