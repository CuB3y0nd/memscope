import { Link } from "@tanstack/react-router";
import type { ReviewPage } from "../checks/pending/queue";
import { ActivityTasks } from "../evidence/activity/tasks";
import { Activity } from "../evidence/activity/timeline";
import type { CaptureSources } from "../journal/settings";

/** Give agent tasks and memory observations separate, directly linkable views. */
export function Traces({
  view,
  focus,
  registration,
  queue,
}: {
  view: "tasks" | "memory";
  focus: { id: string; source: string } | undefined;
  registration: CaptureSources | undefined;
  queue: ReviewPage | undefined;
}) {
  return (
    <>
      <nav className="trace-nav" aria-label="Trace views">
        <Link
          to="/traces"
          search={{ trace: "tasks" }}
          aria-current={view === "tasks" ? "page" : undefined}
        >
          Tasks
        </Link>
        <Link
          to="/traces"
          search={{ trace: "memory" }}
          aria-current={view === "memory" ? "page" : undefined}
        >
          Memory activity
        </Link>
      </nav>
      {view === "tasks" ? (
        <ActivityTasks />
      ) : (
        <Activity
          key={focus ? `${focus.source}/${focus.id}` : undefined}
          focus={focus}
          registration={registration}
          queue={queue}
        />
      )}
    </>
  );
}
