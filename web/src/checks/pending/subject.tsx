import { useEffect, useRef, useState } from "react";
import { eventPreview } from "../../evidence/activity/event-title";
import { useObservation } from "../../evidence/observation";
import type { PendingCheck } from "../../journal/evidence/check";

/** Identify an inconclusive check by a short preview of its actual subject. */
export function ReviewSubject({
  item,
  name,
  elapsed,
}: {
  item: PendingCheck;
  name: string;
  elapsed: string;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  const [visible, setVisible] = useState(false);
  const inconclusive = item.check_id !== null;
  useEffect(() => {
    const target = heading.current;
    if (!inconclusive || !target) return;
    // Avoid reading the whole queue just to render the visible rows.
    const observer = new IntersectionObserver(([entry]) => {
      setVisible(entry?.isIntersecting ?? false);
    });
    observer.observe(target);
    return () => {
      observer.disconnect();
    };
  }, [inconclusive]);
  const { source_id, event_id } = item.subject;
  const observation = useObservation(
    source_id,
    event_id,
    inconclusive && visible,
  );
  const payload =
    inconclusive &&
    observation.isSuccess &&
    BigInt(observation.data.position) <= BigInt(item.through)
      ? observation.data.observation.payload
      : undefined;
  const preview =
    payload &&
    (payload.kind !== "task_result" || typeof payload.output === "string")
      ? eventPreview(payload)?.trim()
      : undefined;
  return (
    <div className="min-w-0">
      <h3 ref={heading} className="line-clamp-2 wrap-anywhere">
        {preview || name}
      </h3>
      <p className="text-sm text-muted">
        {inconclusive ? "Inconclusive" : "Pending"}
        {preview && <> · {name}</>} · {elapsed} ago
      </p>
    </div>
  );
}
