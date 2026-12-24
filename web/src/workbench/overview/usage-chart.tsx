import { Link } from "@tanstack/react-router";
import { useState } from "react";
import type { CodexUsage } from "../../journal/overview";
import { DetailDialog } from "../../ui/detail-dialog";
import { DailyPlot, activeDay, type PlotFocus } from "./daily-plot";
import { count, dayLabel, duration } from "./format";

const series = [
  { key: "analyst", label: "Analyst" },
  { key: "review", label: "Checks & verification" },
] as const;
type Role = (typeof series)[number]["key"];

const creditFormat = new Intl.NumberFormat(undefined, {
  maximumSignificantDigits: 5,
  roundingMode: "trunc",
});

function credits(value: string) {
  return creditFormat.format(Number(value));
}

function usd(value: string) {
  const amount = Number(value);
  if (amount > 0 && amount < 0.000001) return "<$0.000001";
  return amount.toLocaleString(undefined, {
    style: "currency",
    currency: "USD",
    currencyDisplay: "narrowSymbol",
    maximumFractionDigits: amount > 0 && amount < 0.01 ? 6 : 4,
    roundingMode: "trunc",
  });
}

function reported(group: CodexUsage["analyst"], value: string) {
  if (group.attempts === "0") return "—";
  if (group.incomplete_tokens === "0") return count(value);
  return value === "0" ? "Unavailable" : `≥${count(value)}`;
}

/** Show cost and turn time for MemScope's Codex work in the selected period. */
export function UsageChart({ usage }: { usage: CodexUsage }) {
  const [selected, setSelected] = useState<string>();
  const [hovered, setHovered] = useState<PlotFocus<Role>>();
  const groups = [usage.analyst, usage.review];
  const attempts = groups.reduce(
    (total, group) => total + BigInt(group.attempts),
    0n,
  );
  const unpriced = groups.reduce(
    (total, group) => total + BigInt(group.unpriced_attempts),
    0n,
  );
  const plot = usage.days.map((day) => ({
    date: day.date,
    values: { analyst: day.analyst_credits, review: day.review_credits },
    annotation:
      day.unpriced_attempts === "0"
        ? undefined
        : `${count(day.unpriced_attempts)} without a final estimate`,
  }));
  const active = activeDay(plot, hovered?.date, selected);
  const activeUsage = usage.days.find((day) => day.date === active?.date);
  const typicalAnalystTurn = usage.analyst.median_elapsed_ms;
  const estimated =
    unpriced === attempts
      ? "—"
      : `${unpriced > 0n ? "≥" : ""}${credits(usage.estimated_credits)}`;
  const dollars =
    usage.reference_usd === null ? undefined : usd(usage.reference_usd);
  return (
    <section
      className="surface dashboard-chart usage-chart"
      aria-labelledby="usage-title"
    >
      <header className="section-head">
        <h3 id="usage-title">Usage</h3>
        <Link to="/settings" hash="models-budget" className="overview-link">
          Budget settings
        </Link>
      </header>
      {attempts === 0n || !active || !activeUsage ? (
        <p className="chart-empty">No usage recorded in this period.</p>
      ) : (
        <>
          <dl className="chart-headline">
            <div>
              <dt>Estimated Codex Credits</dt>
              <dd>{estimated}</dd>
            </div>
            <div>
              <dt>Reference USD</dt>
              <dd>
                {dollars
                  ? `${usage.unpriced_usd_attempts !== "0" && !dollars.startsWith("<") ? "≥" : ""}${dollars}`
                  : "—"}
              </dd>
            </div>
            <div>
              <dt>Median Analyst Turn</dt>
              <dd>
                {typicalAnalystTurn === null
                  ? "—"
                  : duration(typicalAnalystTurn)}
              </dd>
            </div>
          </dl>
          <UsageLegend day={activeUsage} focused={hovered?.series} />
          <DailyPlot
            days={plot}
            series={series}
            label="Estimated credits by day"
            active={active}
            hovered={hovered}
            selected={selected}
            highlight={setHovered}
            select={(date) => {
              setSelected(selected === date ? undefined : date);
            }}
            format={credits}
            minScale={0.0001}
            style="lines"
          />
          {activeUsage.unpriced_usd_attempts !== "0" && (
            <p className="usage-coverage">
              {count(activeUsage.unpriced_usd_attempts)} without a USD estimate
            </p>
          )}
          <footer className="usage-footer">
            <UsageDetails usage={usage} />
          </footer>
        </>
      )}
    </section>
  );
}

function UsageLegend({
  day,
  focused,
}: {
  day: CodexUsage["days"][number];
  focused: Role | undefined;
}) {
  return (
    <div className="usage-readout">
      <time dateTime={day.date}>{dayLabel(day.date, true)}</time>
      <table aria-label="Daily values">
        <thead>
          <tr>
            <th scope="col">
              <span className="sr-only">Work</span>
            </th>
            <th scope="col">Credits</th>
            <th scope="col">USD</th>
          </tr>
        </thead>
        <tbody>
          {series.map(({ key, label }) => {
            const reference = day[`${key}_usd`];
            return (
              <tr
                key={key}
                data-series={key}
                data-dimmed={
                  focused === undefined ? undefined : focused !== key
                }
              >
                <th scope="row">
                  <span className="chart-dot" aria-hidden="true" />
                  {label}
                </th>
                <td>{credits(day[`${key}_credits`])}</td>
                <td>{reference === null ? "—" : usd(reference)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function UsageDetails({ usage }: { usage: CodexUsage }) {
  return (
    <DetailDialog title="Usage Details">
      <div className="detail-stack text-sm">
        <p className="text-muted">
          Reference USD applies published Standard Codex token rates to recorded
          usage.
        </p>
        {usage.unpriced_usd_attempts !== "0" && (
          <p className="text-muted">
            {count(usage.unpriced_usd_attempts)} of{" "}
            {count(
              (
                BigInt(usage.analyst.attempts) + BigInt(usage.review.attempts)
              ).toString(),
            )}{" "}
            attempts lack a USD estimate for this period.
          </p>
        )}
        <a
          className="overview-link"
          href="https://help.openai.com/en/articles/20001415-chatgpt-rate-card-for-enterprise-usd-pricing#standard-rates-by-model"
          target="_blank"
          rel="noreferrer"
        >
          OpenAI USD rate card
        </a>
        {series.map(({ key, label }) => {
          const group = usage[key];
          return (
            <section
              key={key}
              className="detail-stack border-t border-rule pt-3"
            >
              <h3>{label}</h3>
              <dl className="usage-details">
                <div>
                  <dt>Attempts</dt>
                  <dd>{count(group.attempts)}</dd>
                </div>
                <div>
                  <dt>Input</dt>
                  <dd>{reported(group, group.input_tokens)}</dd>
                </div>
                <div>
                  <dt>Cached Input</dt>
                  <dd>{reported(group, group.cached_input_tokens)}</dd>
                </div>
                <div>
                  <dt>Output</dt>
                  <dd>{reported(group, group.output_tokens)}</dd>
                </div>
                <div>
                  <dt>Timed Turns</dt>
                  <dd>{count(group.timed_attempts)}</dd>
                </div>
                <div>
                  <dt>Median Turn</dt>
                  <dd>
                    {group.median_elapsed_ms === null
                      ? "—"
                      : duration(group.median_elapsed_ms)}
                  </dd>
                </div>
              </dl>
            </section>
          );
        })}
      </div>
    </DetailDialog>
  );
}
