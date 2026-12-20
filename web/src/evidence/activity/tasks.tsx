import { useQuery } from "@tanstack/react-query";
import { z } from "zod";
import { readJournal } from "../../journal/client";
import { capturedRun } from "../../journal/evidence/references";
import {
  capturedText,
  journalPosition,
  taskResult,
} from "../../journal/evidence/schema";
import { ReadError } from "../../ui/status";
import { EvidenceLink } from "../links";
import { describeTaskInput, taskInputPreview } from "../task-input";

const taskList = z.object({
  through: journalPosition,
  truncated: z.boolean(),
  tasks: z
    .array(
      z.object({
        source_id: z.string(),
        run_id: z.string(),
        input: capturedText,
        outcome: taskResult.shape.outcome.nullable(),
      }),
    )
    .max(100),
});

type Task = {
  source: string;
  run: string;
  question: string;
  outcome: string | null;
  savedNote: boolean;
};

/** List actual starts independently of the raw Activity event cursor. */
export function ActivityTasks() {
  const index = useQuery({
    queryKey: ["activity-tasks"],
    queryFn: ({ signal }) => readJournal("tasks", taskList, signal),
  });
  if (index.isError) return <ReadError error={index.error} />;
  if (!index.isSuccess) return null;
  const { through, tasks, truncated } = index.data;
  const visible = tasks.map((entry): Task => ({
    source: entry.source_id,
    run: entry.run_id,
    question: taskInputPreview(entry.input) ?? "Captured task",
    savedNote:
      entry.input.status === "available" &&
      describeTaskInput(entry.input.text).operation === "save_note",
    outcome: entry.outcome,
  }));
  const requests = visible.filter((task) => !task.savedNote);
  const saves = visible.filter((task) => task.savedNote);
  if (visible.length === 0) return null;
  return (
    <section aria-label="Recent tasks" className="border-b border-rule p-4">
      {requests.length > 0 && (
        <>
          <h3 className="mb-2">Tasks</h3>
          <TaskLinks tasks={requests} through={through} />
        </>
      )}
      {truncated && (
        <p className="text-sm text-muted">
          Older starts are available in Activity history.
        </p>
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
            <p className="line-clamp-2 wrap-anywhere">{task.question}</p>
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
