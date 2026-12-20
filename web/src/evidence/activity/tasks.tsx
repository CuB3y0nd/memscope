import type { Event } from "../../journal/evidence/event";
import { capturedRun } from "../../journal/evidence/references";
import { EvidenceLink } from "../links";
import { describeTaskInput, taskInputPreview } from "../task-input";

type Task = {
  source: string;
  run: string;
  question?: string;
  outcome?: string;
  savedNote?: boolean;
  modelRequest?: boolean;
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
      if (payload.input.status === "available") {
        task.savedNote =
          describeTaskInput(payload.input.text).operation === "save_note";
      }
    }
    if (payload.kind === "context_use") task.modelRequest = true;
    if (payload.kind === "task_result") task.outcome = payload.outcome;
    tasks.set(key, task);
  }
  const visible = [...tasks.values()].filter(
    (task) => task.question || task.modelRequest,
  );
  const requests = visible.filter((task) => !task.savedNote);
  const saves = visible.filter((task) => task.savedNote);
  if (visible.length === 0) return null;
  return (
    <section
      aria-label="Tasks in this activity window"
      className="border-b border-rule p-4"
    >
      {requests.length > 0 && (
        <>
          <h3 className="mb-2">Tasks</h3>
          <TaskLinks tasks={requests} through={through} />
        </>
      )}
      {saves.length > 0 && (
        <details className={requests.length ? "mt-3" : undefined}>
          <summary className="cursor-pointer text-sm font-medium text-muted">
            Saved notes ({saves.length})
          </summary>
          <TaskLinks tasks={saves} through={through} />
        </details>
      )}
    </section>
  );
}

function TaskLinks({ tasks, through }: { tasks: Task[]; through: string }) {
  return (
    <ul className="grid gap-3">
      {tasks.map((task) => (
        <li
          key={`${task.source}/${task.run}`}
          className="flex flex-wrap items-baseline justify-between gap-x-5 gap-y-1"
        >
          <div className="min-w-0 max-w-[68ch]">
            <p className="line-clamp-2 wrap-anywhere">
              {task.question ?? "Model request"}
            </p>
            {task.outcome && !task.savedNote && (
              <p className="text-sm text-muted capitalize">{task.outcome}</p>
            )}
          </div>
          <EvidenceLink reference={capturedRun(task.source, task.run, through)}>
            {task.savedNote ? "View save activity" : "View task timeline"}
          </EvidenceLink>
        </li>
      ))}
    </ul>
  );
}
