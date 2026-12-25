import type { ReceivedAt } from "../../journal/evidence/schema";

/**
 * Localize an instant recorded by the Journal. Browsers can interpret the
 * wire value as local wall time unless the UTC offset is explicit.
 */
export function ReceiptTime({
  value,
  compact = false,
}: {
  value: ReceivedAt;
  compact?: boolean;
}) {
  const instant = value.replace(" ", "T") + "Z";
  const date = new Date(instant);
  return (
    <time
      dateTime={instant}
      title={compact ? date.toLocaleString() : undefined}
    >
      {date.toLocaleString(
        undefined,
        compact
          ? {
              month: "short",
              day: "numeric",
              hour: "2-digit",
              minute: "2-digit",
              second: "2-digit",
            }
          : undefined,
      )}
    </time>
  );
}
