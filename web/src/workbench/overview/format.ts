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
