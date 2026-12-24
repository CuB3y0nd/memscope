/** Outcome order and labels are shared by the chart and its recorded check list. */
export const outcomes = {
  satisfied: "Passed",
  violated: "Violated",
  inconclusive: "Inconclusive",
} as const;

/** Display the server's exact decimal count in the browser locale. */
export function count(value: string) {
  return BigInt(value).toLocaleString();
}

/** Format a day supplied in local-calendar form without applying a second offset. */
export function dayLabel(date: string, weekday = false) {
  return new Date(date).toLocaleDateString(undefined, {
    weekday: weekday ? "short" : undefined,
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
}

/** Format a measured duration without rounding a short turn to zero. */
export function duration(milliseconds: string) {
  const value = Number(milliseconds);
  if (value < 1000) return `${count(milliseconds)} ms`;
  if (value < 60_000)
    return `${(value / 1000).toLocaleString(undefined, { maximumFractionDigits: 1 })} s`;
  if (value < 3_600_000)
    return `${count(String(Math.floor(value / 60_000)))} min`;
  if (value < 86_400_000)
    return `${count(String(Math.floor(value / 3_600_000)))} hr`;
  return `${count(String(Math.floor(value / 86_400_000)))} days`;
}
