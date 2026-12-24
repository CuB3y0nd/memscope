import { scaleBand, scaleLinear } from "d3-scale";
import { stack } from "d3-shape";
import { useId, useRef, useState, type CSSProperties } from "react";
import type { CheckDay } from "../../journal/overview";
import { DayResults } from "./day-results";
import { count, dayLabel, outcomes } from "./format";

const kinds = ["satisfied", "violated", "inconclusive"] as const;
const plotWidth = 1000;
const plotHeight = 170;
const top = 10;

/** Draw a count-based trend. Native buttons expose each day to touch and keyboard. */
export function CheckChart({ days, zone }: { days: CheckDay[]; zone: string }) {
  const [selected, setSelected] = useState<string>();
  const [hovered, setHovered] = useState<string>();
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);
  const details = useId();
  const values = days.map(({ date, ...counts }) => ({
    date,
    satisfied: Number(counts.satisfied),
    violated: Number(counts.violated),
    inconclusive: Number(counts.inconclusive),
  }));
  const highlighted =
    days.find(({ date }) => date === hovered) ??
    days.find(({ date }) => date === selected) ??
    days.findLast((day) => kinds.some((kind) => day[kind] !== "0")) ??
    days.at(-1);
  if (!highlighted) return null;

  const dayIndex = days.indexOf(highlighted);
  const x = scaleBand()
    .domain(days.map((day) => day.date))
    .range([0, plotWidth])
    .paddingInner(0.44)
    .paddingOuter(0.22);
  const max = Math.max(
    1,
    ...values.map((day) => day.satisfied + day.violated + day.inconclusive),
  );
  const y = scaleLinear().domain([0, max]).range([plotHeight, top]).nice(4);
  const ticks = y.ticks(4).filter(Number.isInteger);
  const bars = stack<(typeof values)[number], (typeof kinds)[number]>().keys(
    kinds,
  )(values);
  const width = x.bandwidth();
  const selection = days.find(({ date }) => date === selected);
  const step = (index: number, key: string) => {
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
  };

  return (
    <>
      <div className="chart-readout">
        <time dateTime={highlighted.date}>
          {dayLabel(highlighted.date, true)}
        </time>
        <ul aria-label="Outcome counts">
          {kinds.map((kind) => (
            <li key={kind} data-outcome={kind}>
              <span className="chart-dot" aria-hidden="true" />
              <span>{outcomes[kind]}</span>
              <strong>{count(highlighted[kind])}</strong>
            </li>
          ))}
        </ul>
      </div>
      <div className="chart-area">
        <div className="chart-axis" aria-hidden="true">
          {ticks.map((tick) => (
            <span
              key={tick}
              style={{ top: `${String((100 * y(tick)) / plotHeight)}%` }}
            >
              {tick.toLocaleString(undefined, { notation: "compact" })}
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
              <rect
                className="chart-focus"
                x={(dayIndex * plotWidth) / days.length}
                y={0}
                width={plotWidth / days.length}
                height={plotHeight}
                rx={5}
              />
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
              {bars.map((layer) => (
                <g key={layer.key} data-outcome={layer.key}>
                  {layer.map(([bottom, upper], index) => {
                    const date = days[index]?.date;
                    if (!date || upper <= bottom) return null;
                    return (
                      <rect
                        className="chart-bar"
                        key={date}
                        x={x(date)}
                        y={y(upper)}
                        width={width}
                        height={Math.max(y(bottom) - y(upper) - 0.7, 0.5)}
                        rx={Math.min(5, width / 7)}
                      />
                    );
                  })}
                </g>
              ))}
            </svg>
            <div
              className="chart-targets"
              role="group"
              aria-label="Check outcomes by day"
              onPointerLeave={() => {
                setHovered(undefined);
              }}
              onBlur={(event) => {
                if (!event.currentTarget.contains(event.relatedTarget))
                  setHovered(undefined);
              }}
            >
              {days.map((day, index) => (
                <button
                  key={day.date}
                  type="button"
                  ref={(node) => {
                    buttons.current[index] = node;
                  }}
                  tabIndex={highlighted.date === day.date ? 0 : -1}
                  aria-label={`${dayLabel(day.date, true)}. ${kinds.map((kind) => `${count(day[kind])} ${outcomes[kind]}`).join(", ")}`}
                  aria-controls={details}
                  aria-expanded={selected === day.date}
                  onFocus={() => {
                    setHovered(day.date);
                  }}
                  onPointerEnter={(event) => {
                    if (event.pointerType === "mouse") setHovered(day.date);
                  }}
                  onKeyDown={(event) => {
                    if (step(index, event.key)) event.preventDefault();
                  }}
                  onClick={() => {
                    setSelected(selected === day.date ? undefined : day.date);
                  }}
                />
              ))}
            </div>
          </div>
          <div className="chart-dates" aria-hidden="true">
            {days.map(({ date }, index) => (
              <span key={date}>
                {days.length === 7 ||
                index % 5 === 0 ||
                index === days.length - 1
                  ? dayLabel(date)
                  : ""}
              </span>
            ))}
          </div>
        </div>
      </div>
      <div id={details}>
        {selection && <DayResults day={selection.date} zone={zone} />}
      </div>
    </>
  );
}
