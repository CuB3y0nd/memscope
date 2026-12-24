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
import { taskInputPreview } from "../task-input";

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

/** Read captured task starts with their outcomes independently of the observation cursor. */
export function useRecentTasks() {
  return useQuery({
    queryKey: ["activity-tasks"],
    queryFn: ({ signal }) => readJournal("tasks", taskList, signal),
  });
}

/** Show recorded agent tasks and open the exact evidence timeline for each. */
export function ActivityTasks() {
  const index = useRecentTasks();
  if (index.isError) return <ReadError error={index.error} />;
  if (!index.isSuccess) return null;
  const { tasks, truncated } = index.data;
  if (!tasks.length)
    return <p className="text-muted">No agent tasks recorded yet.</p>;
  return (
    <section aria-label="Recorded tasks" className="surface trace-tasks">
      <ul className="divide-y divide-rule">
        {tasks.map((task) => {
          const title = taskInputPreview(task.input) ?? "Captured task";
          const outcome = task.outcome ?? "No recorded result";
          return (
            <li key={`${task.source_id}/${task.run_id}`}>
              <EvidenceLink
                reference={capturedRun(task.source_id, task.run_id)}
                row={{ label: title, description: outcome }}
              >
                <span className="record-preview font-medium">{title}</span>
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
                  {outcome}
                </span>
              </EvidenceLink>
            </li>
          );
        })}
      </ul>
      {truncated && (
        <p className="px-4 py-3 text-sm text-muted">
          Showing tasks from the most recent captured starts.
        </p>
      )}
    </section>
  );
}
