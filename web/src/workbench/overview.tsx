import { Link } from "@tanstack/react-router";
import { ChevronRight } from "lucide-react";
import type { ReviewPage } from "../checks/pending/queue";
import { useRecentTasks } from "../evidence/activity/tasks";
import { taskInputPreview } from "../evidence/task-input";
import { findingPath } from "../journal/evidence/finding";
import { useFindingInbox } from "../evidence/finding-inbox";
import { findingHeadline } from "../evidence/finding-title";
import { useFindingStages } from "./findings/status";

/** Summarize findings and tasks, with a review link when a check is waiting. */
export function Overview({
  findingsAvailable,
  queue,
}: {
  findingsAvailable: boolean;
  queue: ReviewPage | undefined;
}) {
  const findings = useFindingInbox(findingsAvailable).data;
  const recentFindings = useFindingStages(findings?.findings.slice(0, 3) ?? []);
  const tasks = useRecentTasks().data;
  const reviewWaiting = queue?.items.some((item) => item.check_id === null);

  return (
    <div className="overview-panels">
      <section className="surface overview-panel" aria-label="Findings">
        <header className="section-head">
          <h2>Findings</h2>
          <Link className="overview-destination" to="/findings" search={{}}>
            All findings <ChevronRight size={14} aria-hidden="true" />
          </Link>
        </header>
        {findings && findings.findings.length === 0 && (
          <p className="section-body text-muted">No findings yet.</p>
        )}
        {!!findings?.findings.length && (
          <ul className="overview-records">
            {recentFindings.map(({ item: finding, stage }) => (
              <li key={findingPath(finding)}>
                <Link to="/findings" search={{ finding: findingPath(finding) }}>
                  <span className="line-clamp-2">
                    {findingHeadline(finding.subject_kind, finding.summary)}
                  </span>
                  <span className="overview-record-status">
                    <span className="finding-stage" data-stage={stage.group}>
                      {stage.label}
                    </span>
                    <time dateTime={finding.checked_at}>
                      {new Date(finding.checked_at).toLocaleDateString()}
                    </time>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
        {reviewWaiting && (
          <footer className="section-foot">
            <Link
              className="overview-destination"
              to="/checks"
              search={{ queue: true }}
            >
              Review queue <ChevronRight size={14} aria-hidden="true" />
            </Link>
          </footer>
        )}
      </section>
      <section className="surface overview-panel" aria-label="Recent tasks">
        <header className="section-head">
          <h2>Recent Tasks</h2>
          <Link
            className="overview-destination"
            to="/traces"
            search={{ trace: "tasks" }}
          >
            All tasks <ChevronRight size={14} aria-hidden="true" />
          </Link>
        </header>
        {tasks && tasks.tasks.length === 0 && (
          <p className="section-body text-muted">No recorded tasks yet.</p>
        )}
        {tasks && tasks.tasks.length > 0 && (
          <ul className="overview-records">
            {tasks.tasks.slice(0, 3).map((task) => (
              <li key={`${task.source_id}/${task.run_id}`}>
                <Link
                  to="/traces"
                  search={{
                    trace: "tasks",
                    kind: "run",
                    id: task.run_id,
                    source: task.source_id,
                  }}
                >
                  <span className="line-clamp-2">
                    {taskInputPreview(task.input) ?? "Captured task"}
                  </span>
                  <span
                    className="finding-stage text-xs capitalize"
                    data-stage={
                      task.outcome === "completed"
                        ? "open"
                        : task.outcome === "failed"
                          ? "attention"
                          : undefined
                    }
                  >
                    {task.outcome ?? "No recorded result"}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
        <footer className="section-foot">
          <Link
            className="overview-destination"
            to="/traces"
            search={{ trace: "memory" }}
          >
            Browse activity <ChevronRight size={14} aria-hidden="true" />
          </Link>
        </footer>
      </section>
    </div>
  );
}
