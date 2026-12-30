import { useState } from "react";
import type { CheckDay } from "../../journal/overview";
import {
  DailyPlot,
  DailyReadout,
  activeDay,
  type PlotFocus,
} from "./daily-plot";
import { count, outcomes } from "./format";

const series = [
  { key: "satisfied", label: outcomes.satisfied },
  { key: "violated", label: outcomes.violated },
  { key: "inconclusive", label: outcomes.inconclusive },
] as const;

/** Drill from daily check counts to exact original decisions. */
export function CheckChart({
  days,
  selected,
  details,
  select,
}: {
  days: CheckDay[];
  selected: string | undefined;
  details: string;
  select: (date: string) => void;
}) {
  const [hovered, setHovered] =
    useState<PlotFocus<(typeof series)[number]["key"]>>();
  const plot = days.map(({ date, ...values }) => ({ date, values }));
  const active = activeDay(plot, hovered?.date, selected);
  if (!active) return null;
  const totals = days.reduce(
    (sum, day) => ({
      decisions:
        sum.decisions +
        BigInt(day.satisfied) +
        BigInt(day.violated) +
        BigInt(day.inconclusive),
      uncertain: sum.uncertain + BigInt(day.inconclusive),
    }),
    { decisions: 0n, uncertain: 0n },
  );

  return (
    <>
      <dl className="chart-headline">
        <div>
          <dt>Original Check Decisions</dt>
          <dd>{totals.decisions.toLocaleString()}</dd>
        </div>
        <div>
          <dt>Inconclusive</dt>
          <dd>{totals.uncertain.toLocaleString()}</dd>
        </div>
      </dl>
      <DailyReadout
        day={active}
        series={series}
        format={count}
        focusedSeries={hovered?.series}
      />
      <DailyPlot
        days={plot}
        series={series}
        label="Check outcomes by day"
        active={active}
        hovered={hovered}
        selected={selected}
        controls={details}
        highlight={setHovered}
        select={select}
        format={count}
        minScale={1}
        wholeTicks
      />
    </>
  );
}
