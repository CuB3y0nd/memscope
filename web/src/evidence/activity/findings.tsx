import { useQueries } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { Flag } from "lucide-react";
import type { Event } from "../../journal/evidence/event";
import { findingPath, type FindingEntry } from "../../journal/evidence/finding";
import { useFindingInbox, writeFindingsQuery } from "../finding-inbox";
import { findingHeadline } from "../finding-title";

function subjectKey(source: string, event: string) {
  return JSON.stringify([source, event]);
}

/** Annotate the current page from the public inbox and complete a truncated lookup by write. */
export function useActivityFindings(events: Event[], enabled: boolean) {
  const inbox = useFindingInbox(enabled);
  const matches = new Map<string, FindingEntry[]>();
  for (const finding of enabled && inbox.isSuccess ? inbox.data.findings : []) {
    const key = subjectKey(finding.subject.source_id, finding.subject.event_id);
    const found = matches.get(key) ?? [];
    found.push(finding);
    matches.set(key, found);
  }
  const writes =
    enabled && inbox.data?.truncated
      ? events.filter(
          ({ observation }) =>
            observation.payload.kind === "mutation" &&
            observation.payload.change === "write",
        )
      : [];
  const exact = useQueries({
    queries: writes.map(({ source_id, observation }) =>
      writeFindingsQuery(source_id, observation.event_id),
    ),
  });
  for (const [index, { source_id, observation }] of writes.entries()) {
    const result = exact[index];
    if (!result?.isSuccess) continue;
    matches.set(
      subjectKey(source_id, observation.event_id),
      result.data.findings,
    );
  }
  return (source: string, event: string) =>
    matches.get(subjectKey(source, event)) ?? [];
}

/** Link a flagged activity row directly to its authorized Finding. */
export function ActivityFindingLinks({
  findings,
}: {
  findings: FindingEntry[];
}) {
  return findings.map((finding) => (
    <Link
      key={findingPath(finding)}
      to="/findings"
      search={{ finding: findingPath(finding) }}
      className="activity-finding"
    >
      <Flag size={13} aria-hidden="true" />
      <span className="font-semibold">Finding</span>
      <span className="activity-finding-title">
        {findingHeadline(finding.subject_kind, finding.summary)}
      </span>
    </Link>
  ));
}
