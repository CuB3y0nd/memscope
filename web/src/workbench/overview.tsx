import { Link } from "@tanstack/react-router";
import { useRecentTasks } from "../evidence/activity/tasks";
import type { ReviewPage } from "../checks/pending/queue";
import { useFindingInbox } from "./findings/inbox";
import { findingHeadline } from "./findings/title";

/** Summarize recent activity with a direct route to each workspace. */
export function Overview({
  findingsAvailable,
  queue,
}: {
  findingsAvailable: boolean;
  queue: ReviewPage | undefined;
}) {
  const findings = useFindingInbox(findingsAvailable).data;
  const tasks = useRecentTasks().data;
  const latest = findings?.findings[0];
  const findingTotal = findings
    ? `${findings.findings.length.toLocaleString()}${findings.truncated ? "+" : ""} confirmed`
    : "Browse confirmed findings";
  const taskTotal = tasks
    ? `${tasks.tasks.length.toLocaleString()}${tasks.truncated ? "+" : ""} recent tasks`
    : "Browse recorded tasks";
  const reviewTotal = queue
    ? `${queue.items.length.toLocaleString()}${queue.truncated ? "+" : ""} outstanding reviews`
    : "Browse check and investigation settings";

  return (
    <div className="overview-cards">
      <section className="surface overview-card" aria-label="Findings">
        <h2>
          <Link to="/findings" search={{}}>
            Findings
          </Link>
        </h2>
        <p>{findingTotal}</p>
        {latest && (
          <p className="line-clamp-2 text-sm text-muted">
            {findingHeadline(latest.subject_kind, latest.summary)}
          </p>
        )}
      </section>
      <section className="surface overview-card" aria-label="Traces">
        <h2>
          <Link to="/traces" search={{}}>
            Traces
          </Link>
        </h2>
        <p>{taskTotal}</p>
        <Link
          className="evidence-link text-sm"
          to="/traces"
          search={{ trace: "memory" }}
        >
          Browse activity
        </Link>
      </section>
      <section className="surface overview-card" aria-label="Trigger">
        <h2>
          <Link to="/checks" search={{}}>
            Trigger
          </Link>
        </h2>
        <p>{reviewTotal}</p>
        {queue?.items.length ? (
          <Link
            className="evidence-link text-sm"
            to="/checks"
            search={{ queue: true }}
          >
            Review queue
          </Link>
        ) : null}
      </section>
    </div>
  );
}
