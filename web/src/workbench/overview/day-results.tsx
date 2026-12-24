import { useInfiniteQuery } from "@tanstack/react-query";
import { EvidenceLink } from "../../evidence/links";
import { readJournal } from "../../journal/client";
import { dailyChecks } from "../../journal/overview";
import { Loading, ReadError } from "../../ui/status";
import { dayLabel, outcomes } from "./format";

/** Open original check results behind one selected column, latest decisions first. */
export function DayResults({ day, zone }: { day: string; zone: string }) {
  const result = useInfiniteQuery({
    queryKey: ["overview", "checks", zone, day],
    initialPageParam: "",
    queryFn: ({ signal, pageParam }) => {
      const args = new URLSearchParams({ zone, day });
      if (pageParam) args.set("after", pageParam);
      return readJournal(
        `overview/checks?${args.toString()}`,
        dailyChecks,
        signal,
      );
    },
    getNextPageParam: (page) => page.next,
  });
  const checks = result.data?.pages.flatMap((page) => page.checks) ?? [];
  return (
    <section className="chart-checks" aria-label={`Checks on ${dayLabel(day)}`}>
      <h3>{dayLabel(day, true)}</h3>
      {result.isPending && <Loading>Reading recorded checks…</Loading>}
      {result.isError && <ReadError error={result.error} />}
      {result.isSuccess && checks.length === 0 && (
        <p className="text-muted">
          No check results were recorded on this day.
        </p>
      )}
      {checks.length > 0 && (
        <ul className="chart-check-list">
          {checks.map((check) => (
            <li key={check.id}>
              <EvidenceLink
                reference={{ kind: "check", id: check.id }}
                row={{
                  label: check.name,
                  description: outcomes[check.outcome],
                }}
              >
                <span className="chart-check-text">
                  {check.preview && (
                    <span className="block truncate font-medium">
                      {check.preview}
                    </span>
                  )}
                  <span
                    className={
                      check.preview
                        ? "block truncate text-muted"
                        : "block truncate font-medium"
                    }
                  >
                    {check.name}
                  </span>
                </span>
                <time dateTime={check.checked_at}>
                  {new Date(check.checked_at).toLocaleTimeString(undefined, {
                    hour: "numeric",
                    minute: "2-digit",
                    timeZone: zone,
                  })}
                </time>
                <span className="chart-outcome" data-outcome={check.outcome}>
                  {outcomes[check.outcome]}
                </span>
              </EvidenceLink>
            </li>
          ))}
        </ul>
      )}
      {result.hasNextPage && (
        <button
          type="button"
          className="button self-start"
          disabled={result.isFetchingNextPage}
          onClick={() => {
            void result.fetchNextPage();
          }}
        >
          More checks
        </button>
      )}
    </section>
  );
}
