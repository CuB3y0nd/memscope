import { useQuery } from "@tanstack/react-query";
import type { z } from "zod";
import { readJournal } from "../../journal/client";
import {
  pendingChecks,
  type EventRef,
  type PendingCheck,
} from "../../journal/evidence/check";

/** Read one public queue for the entire view. Only the queue itself displays live ages. */
export function useReviewQueue(enabled: boolean, refreshAge = false) {
  return useQuery({
    enabled,
    queryKey: ["pending-checks"],
    queryFn: ({ signal }) =>
      readJournal("checks/pending", pendingChecks, signal),
    refetchInterval: (query) =>
      refreshAge && query.state.data?.items.length ? 30_000 : false,
  });
}

/** Public outstanding work is a bounded page. Absence never proves a check passed. */
export type ReviewPage = z.infer<typeof pendingChecks>;

/** Match only the original recording. Different sources may reuse an event ID. */
export function checksFor(items: PendingCheck[], subject: EventRef) {
  return items.filter(
    (item) =>
      item.subject.source_id === subject.source_id &&
      item.subject.event_id === subject.event_id,
  );
}
