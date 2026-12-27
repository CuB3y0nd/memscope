import type { CodexUsage } from "../src/journal/overview.ts";
import type { ReplayCase } from "./scenarios.ts";

type Receipt = ReplayCase["usage"][number];

function sumAmount(rows: Receipt[], key: "credits" | "usd") {
  const amounts = rows.flatMap((row) => row[key] ?? []);
  if (!amounts.length) return rows.length ? null : "0";
  return amounts
    .reduce((sum, amount) => sum + Number(amount), 0)
    .toFixed(10)
    .replace(/\.?0+$/, "");
}

function summarize(rows: Receipt[]) {
  const elapsed = rows
    .map(({ elapsed }) => elapsed)
    .filter((value) => value > 0)
    .sort((a, b) => a - b);
  const tokens = (index: 0 | 1 | 2) =>
    String(rows.reduce((sum, row) => sum + (row.tokens?.[index] ?? 0), 0));
  return {
    attempts: String(rows.length),
    unpriced_attempts: String(
      rows.filter(({ credits }) => credits === null).length,
    ),
    incomplete_tokens: String(
      rows.filter(({ tokens }) => tokens === null).length,
    ),
    input_tokens: tokens(0),
    cached_input_tokens: tokens(1),
    output_tokens: tokens(2),
    timed_attempts: String(elapsed.length),
    median_elapsed_ms: elapsed.length
      ? String(elapsed[Math.floor((elapsed.length - 1) / 2)])
      : null,
  };
}

/** Project the archived receipts that have played so far onto Overview's charts. */
export function recordedUsage(
  days: string[],
  byDay: (at: number) => string,
  receipts: Receipt[],
): CodexUsage {
  const shown = receipts.filter(({ at }) => days.includes(byDay(at)));
  const unpriced = (rows: Receipt[]) =>
    String(rows.filter(({ usd }) => usd === null).length);
  return {
    analyst: summarize(shown.filter(({ analyst }) => analyst)),
    review: summarize(shown.filter(({ analyst }) => !analyst)),
    estimated_credits: sumAmount(shown, "credits") ?? "0",
    reference_usd: sumAmount(shown, "usd"),
    unpriced_usd_attempts: unpriced(shown),
    days: days.map((date) => {
      const rows = shown.filter(({ at }) => byDay(at) === date);
      const analyst = rows.filter((item) => item.analyst);
      const review = rows.filter((item) => !item.analyst);
      return {
        date,
        analyst_credits: sumAmount(analyst, "credits") ?? "0",
        review_credits: sumAmount(review, "credits") ?? "0",
        analyst_usd: sumAmount(analyst, "usd"),
        review_usd: sumAmount(review, "usd"),
        attempts: String(rows.length),
        unpriced_attempts: String(
          rows.filter(({ credits }) => credits === null).length,
        ),
        unpriced_usd_attempts: unpriced(rows),
      };
    }),
  };
}
