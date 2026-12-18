import type { ReceivedAt } from "../../journal/evidence/schema";

/**
 * Localize an instant recorded by the Journal. Browsers can interpret the
 * wire value as local wall time unless the UTC offset is explicit.
 */
export function ReceiptTime({ value }: { value: ReceivedAt }) {
  const instant = value.replace(" ", "T") + "Z";
  return <time dateTime={instant}>{new Date(instant).toLocaleString()}</time>;
}
