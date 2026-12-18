import type { Event } from "../../journal/evidence/event";
import { capturedRun } from "../../journal/evidence/references";
import { EvidenceLink } from "../links";
import { taskInputPreview } from "../task-input";

type Task = {
  source: string;
  run: string;
  question?: string;
  outcome?: string;
};

/** Offer a stable task entry even when its start is outside the visible event page. */
export function ActivityTasks({
  events,
  through,
}: {
  events: Event[];
  through: string;
}) {
  const tasks = new Map<string, Task>();
  for (const { source_id: source, observation } of events) {
    const { run_id: run, payload } = observation;
    if (
      !run ||
      (payload.kind !== "task_started" &&
        payload.kind !== "context_use" &&
        payload.kind !== "task_result")
    )
      continue;
    const key = `${source}/${run}`;
    const task = tasks.get(key) ?? { source, run };
    if (payload.kind === "task_started") {
      const question = taskInputPreview(payload.input);
      if (question) task.question = question;
    }
    if (payload.kind === "task_result") task.outcome = payload.outcome;
    tasks.set(key, task);
  }
  if (tasks.size === 0) return null;
  return (
    <section
      aria-label="Tasks in this activity window"
      className="border-b border-rule p-4"
    >
      <h3 className="mb-2">Tasks</h3>
      <ul className="grid gap-3">
        {Array.from(tasks, ([key, task]) => (
          <li
            key={key}
            className="flex flex-wrap items-baseline justify-between gap-x-5 gap-y-1"
          >
            <div className="min-w-0 max-w-[68ch]">
              <p className="line-clamp-2 wrap-anywhere">
                {task.question ?? "Recorded task"}
              </p>
              {task.outcome && (
                <p className="text-sm text-muted capitalize">{task.outcome}</p>
              )}
            </div>
            <EvidenceLink
              reference={capturedRun(task.source, task.run, through)}
            >
              View task timeline
            </EvidenceLink>
          </li>
        ))}
      </ul>
    </section>
  );
}
