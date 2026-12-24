import { scaleBand, scaleLinear } from "d3-scale";
import { stack } from "d3-shape";
import { useRef, type CSSProperties } from "react";
import { dayLabel } from "./format";

const plotWidth = 1000;
const plotHeight = 170;

/** One calendar bucket, with values accessible independently of the drawing. */
export type PlotDay<K extends string> = {
  date: string;
  values: Record<K, string>;
  annotation?: string | undefined;
};

type Series<K extends string> = ReadonlyArray<{ key: K; label: string }>;

/** Draw daily stacked values and surface each date as a native keyboard target. */
export function DailyPlot<K extends string>({
  days,
  series,
  label,
  active,
  selected,
  controls,
  highlight,
  select,
  format,
  minScale,
  wholeTicks = false,
}: {
  days: PlotDay<K>[];
  series: Series<K>;
  label: string;
  active: PlotDay<K>;
  selected: string | undefined;
  controls?: string;
  highlight: (date: string | undefined) => void;
  select: (date: string) => void;
  format: (value: string) => string;
  minScale: number;
  wholeTicks?: boolean;
}) {
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);
  const dates = days.map((day) => day.date);
  const keys = series.map(({ key }) => key);
  const x = scaleBand(dates, [0, plotWidth])
    .paddingInner(0.44)
    .paddingOuter(0.22);
  const max = Math.max(
    minScale,
    ...days.map(({ values }) =>
      keys.reduce((sum, key) => sum + Number(values[key]), 0),
    ),
  );
  const y = scaleLinear().domain([0, max]).range([plotHeight, 11]).nice(4);
  const ticks = y
    .ticks(4)
    .filter((tick) => !wholeTicks || Number.isInteger(tick));
  const layers = stack<PlotDay<K>, K>()
    .keys(keys)
    .value((day, key) => Number(day.values[key]))(days);
  const width = x.bandwidth();

  function move(index: number, key: string) {
    const next =
      key === "ArrowLeft"
        ? Math.max(0, index - 1)
        : key === "ArrowRight"
          ? Math.min(days.length - 1, index + 1)
          : key === "Home"
            ? 0
            : key === "End"
              ? days.length - 1
              : undefined;
    if (next !== undefined) buttons.current[next]?.focus();
    return next !== undefined;
  }

  return (
    <div className="chart-area">
      <div className="chart-axis" aria-hidden="true">
        {ticks.map((tick) => (
          <span
            key={tick}
            style={{ top: `${String((100 * y(tick)) / plotHeight)}%` }}
          >
            {tick.toLocaleString(undefined, {
              notation: "compact",
              maximumSignificantDigits: 3,
            })}
          </span>
        ))}
      </div>
      <div
        className="chart-grid"
        style={{ "--chart-days": days.length } as CSSProperties}
      >
        <div className="chart-plot">
          <svg
            viewBox={[0, 0, plotWidth, plotHeight].join(" ")}
            preserveAspectRatio="none"
            aria-hidden="true"
          >
            {ticks.map((tick) => (
              <line
                className="chart-rule"
                key={tick}
                x1={0}
                x2={plotWidth}
                y1={y(tick)}
                y2={y(tick)}
                vectorEffect="non-scaling-stroke"
              />
            ))}
            {layers.map((layer) => (
              <g key={layer.key} data-series={layer.key}>
                {layer.map(([bottom, upper], index) => {
                  const date = dates[index];
                  if (!date || upper <= bottom) return null;
                  return (
                    <rect
                      className="chart-bar"
                      key={date}
                      x={x(date)}
                      y={y(upper)}
                      width={width}
                      height={Math.max(y(bottom) - y(upper) - 0.8, 0.7)}
                      data-highlight={date === active.date}
                      rx={Math.min(5, width / 7)}
                    />
                  );
                })}
              </g>
            ))}
          </svg>
        </div>
        <div
          className="chart-targets"
          role="group"
          aria-label={label}
          onPointerLeave={() => {
            highlight(undefined);
          }}
          onBlur={(event) => {
            if (!event.currentTarget.contains(event.relatedTarget))
              highlight(undefined);
          }}
        >
          {days.map((day, index) => {
            const isSelected = selected === day.date;
            const showDate =
              days.length === 7 || index % 5 === 0 || index === days.length - 1;
            const values = series.map(
              ({ key, label: name }) => `${format(day.values[key])} ${name}`,
            );
            return (
              <button
                key={day.date}
                type="button"
                ref={(node) => {
                  buttons.current[index] = node;
                }}
                tabIndex={active.date === day.date ? 0 : -1}
                aria-label={[
                  dayLabel(day.date, true),
                  ...values,
                  day.annotation,
                ]
                  .filter(Boolean)
                  .join(", ")}
                aria-controls={controls}
                aria-expanded={controls ? isSelected : undefined}
                aria-pressed={controls ? undefined : isSelected}
                data-highlight={day.date === active.date}
                data-selected={isSelected}
                data-incomplete={day.annotation ? true : undefined}
                onFocus={() => {
                  highlight(day.date);
                }}
                onPointerEnter={(event) => {
                  if (event.pointerType === "mouse") highlight(day.date);
                }}
                onKeyDown={(event) => {
                  if (move(index, event.key)) event.preventDefault();
                }}
                onClick={() => {
                  select(day.date);
                }}
              >
                <span aria-hidden="true" className="chart-date">
                  {showDate ? dayLabel(day.date) : ""}
                </span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}

/** Read exact values instead of requiring the operator to decode colored bars. */
export function DailyReadout<K extends string>({
  day,
  series,
  format,
}: {
  day: PlotDay<K>;
  series: Series<K>;
  format: (value: string) => string;
}) {
  return (
    <div className="chart-readout">
      <time dateTime={day.date}>{dayLabel(day.date, true)}</time>
      <ul aria-label="Daily values">
        {series.map(({ key, label }) => (
          <li key={key} data-series={key}>
            <span className="chart-dot" aria-hidden="true" />
            <span>{label}</span>
            <strong>{format(day.values[key])}</strong>
          </li>
        ))}
      </ul>
      {day.annotation && <p>{day.annotation}</p>}
    </div>
  );
}

/** Prefer the hovered or selected date, then the latest nonempty bucket. */
export function activeDay<K extends string>(
  days: PlotDay<K>[],
  hovered: string | undefined,
  selected: string | undefined,
) {
  return (
    days.find(({ date }) => date === hovered) ??
    days.find(({ date }) => date === selected) ??
    days.findLast(
      ({ values, annotation }) =>
        Object.values(values).some((value) => value !== "0") || annotation,
    ) ??
    days.at(-1)
  );
}
