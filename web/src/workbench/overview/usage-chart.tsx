import { Link } from "@tanstack/react-router";
import { useState } from "react";
import type { CodexUsage } from "../../journal/overview";
import { DetailDialog } from "../../ui/detail-dialog";
import {
  CreditPriceDialog,
  estimatedUsd,
  loadCreditPrice,
} from "./credit-price";
import {
  DailyPlot,
  DailyReadout,
  activeDay,
  type PlotFocus,
} from "./daily-plot";
import { count, duration } from "./format";

const series = [
  { key: "analyst", label: "Analyst" },
  { key: "review", label: "Checks & verification" },
] as const;

const creditFormat = new Intl.NumberFormat(undefined, {
  maximumSignificantDigits: 5,
  roundingMode: "trunc",
});

function credits(value: string) {
  return creditFormat.format(Number(value));
}

function reported(group: CodexUsage["analyst"], value: string) {
  if (group.attempts === "0") return "—";
  if (group.incomplete_tokens === "0") return count(value);
  return value === "0" ? "Unavailable" : `≥${count(value)}`;
}

/** Show cost and turn time for MemScope's Codex work in the selected period. */
export function UsageChart({ usage }: { usage: CodexUsage }) {
  const [selected, setSelected] = useState<string>();
  const [hovered, setHovered] =
    useState<PlotFocus<(typeof series)[number]["key"]>>();
  const [price, setPrice] = useState(loadCreditPrice);
  const groups = [usage.analyst, usage.review];
  const attempts = groups.reduce(
    (total, group) => total + BigInt(group.attempts),
    0n,
  );
  const unpriced = groups.reduce(
    (total, group) => total + BigInt(group.unpriced_attempts),
    0n,
  );
  const unconfirmed = groups.reduce(
    (total, group) => total + BigInt(group.unconfirmed_charges),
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
  const typicalAnalystTurn = usage.analyst.median_elapsed_ms;
  const estimated =
    unpriced === attempts
      ? "—"
      : `${unpriced > 0n ? "≥" : ""}${credits(usage.estimated_credits)}`;
  const dollars =
    price && unpriced !== attempts
      ? estimatedUsd(usage.estimated_credits, price)
      : undefined;
  const confirmedDollars =
    price && unconfirmed !== attempts
      ? estimatedUsd(usage.charged_credits, price)
      : undefined;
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
      {attempts === 0n || !active ? (
        <p className="chart-empty">No usage recorded in this period.</p>
      ) : (
        <>
          <dl className="chart-headline">
            <div>
              <dt>Estimated Codex Credits</dt>
              <dd>{estimated}</dd>
            </div>
            <div>
              <dt>Estimated USD</dt>
              <dd>
                {dollars
                  ? `${unpriced > 0n && !dollars.startsWith("<") ? "≥" : ""}${dollars}`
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
          <DailyReadout
            day={active}
            series={series}
            focusedSeries={hovered?.series}
            format={(value) =>
              price
                ? `${credits(value)} cr · ${estimatedUsd(value, price)}`
                : credits(value)
            }
          />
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
          <footer className="usage-footer">
            <span>
              {unconfirmed === attempts
                ? "Purchased charge unconfirmed"
                : `${unconfirmed > 0n ? "≥" : ""}${credits(usage.charged_credits)} purchased Credits confirmed`}
              {confirmedDollars && ` · ${confirmedDollars} at your rate`}
            </span>
            <div className="usage-actions">
              <CreditPriceDialog price={price} change={setPrice} />
              <UsageDetails usage={usage} />
            </div>
          </footer>
        </>
      )}
    </section>
  );
}

function UsageDetails({ usage }: { usage: CodexUsage }) {
  return (
    <DetailDialog title="Usage Details">
      <div className="detail-stack text-sm">
        <p className="text-muted">
          Estimates price recorded usage as Credits. Confirmed charges can
          differ with your included quota. Turn time covers model requests.
        </p>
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
