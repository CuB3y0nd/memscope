import { useInfiniteQuery } from "@tanstack/react-query";
import { ArrowUpRight, X } from "lucide-react";
import { EvidenceLink } from "../../evidence/links";
import { readJournal } from "../../journal/client";
import { dailyChecks } from "../../journal/overview";
import { Loading, ReadError } from "../../ui/status";
import { dayLabel, outcomes } from "./format";

/** Open original check results behind one selected column, latest decisions first. */
export function DayResults({
  day,
  zone,
  close,
}: {
  day: string;
  zone: string;
  close: () => void;
}) {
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
    <section
      className="surface chart-checks"
      aria-label={`Checks on ${dayLabel(day)}`}
    >
      <header className="section-head">
        <h3>Checks on {dayLabel(day, true)}</h3>
        <div className="flex items-center gap-2">
          {checks.length > 0 && (
            <span className="text-xs text-muted tabular-nums">
              {checks.length.toLocaleString()}{" "}
              {result.hasNextPage
                ? "loaded"
                : checks.length === 1
                  ? "result"
                  : "results"}
            </span>
          )}
          <button
            type="button"
            className="button quiet icon-button"
            aria-label="Close daily checks"
            onClick={close}
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>
      </header>
      {result.isPending && <Loading>Reading recorded checks…</Loading>}
      {result.isError && <ReadError error={result.error} />}
      {result.isSuccess && checks.length === 0 && (
        <p className="section-body text-sm text-muted">
          No check results were recorded on this day.
        </p>
      )}
      {checks.length > 0 && (
        <ul className="chart-check-list" aria-label="Recorded checks">
          {checks.map((check) => (
            <li key={check.id}>
              <EvidenceLink
                reference={{ kind: "check", id: check.id }}
                row={{
                  label: check.preview ?? check.name,
                  description: check.preview
                    ? `${check.name}, ${outcomes[check.outcome]}`
                    : outcomes[check.outcome],
                }}
              >
                <span className="chart-check-text">
                  {check.preview && (
                    <span className="line-clamp-2 font-medium wrap-anywhere">
                      {check.preview}
                    </span>
                  )}
                  <span
                    className={
                      check.preview
                        ? "block text-xs text-muted"
                        : "block font-medium"
                    }
                  >
                    {check.name}
                  </span>
                </span>
                <span className="chart-check-meta">
                  <time dateTime={check.checked_at}>
                    {new Date(check.checked_at).toLocaleTimeString(undefined, {
                      hour: "numeric",
                      minute: "2-digit",
                      timeZone: zone,
                    })}
                  </time>
                  <span className="chart-outcome" data-series={check.outcome}>
                    {outcomes[check.outcome]}
                  </span>
                </span>
                <ArrowUpRight
                  size={15}
                  className="chart-check-arrow"
                  aria-hidden="true"
                />
              </EvidenceLink>
            </li>
          ))}
        </ul>
      )}
      {result.hasNextPage && (
        <button
          type="button"
          className="button quiet chart-more"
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
