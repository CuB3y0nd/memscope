import type { ReviewPage } from "../checks/pending/queue";
import { ActivityTasks } from "../evidence/activity/tasks";
import { Activity } from "../evidence/activity/timeline";
import { EvidenceLookup } from "../evidence/lookup";

/** Render the selected task or memory view with its own evidence entry point. */
export function Traces({
  view,
  focus,
  queue,
  findingsAvailable,
}: {
  view: "tasks" | "memory";
  focus: { id: string; source: string } | undefined;
  queue: ReviewPage | undefined;
  findingsAvailable: boolean;
}) {
  if (view === "tasks") return <ActivityTasks />;
  return (
    <EvidenceLookup>
      <Activity
        key={focus ? `${focus.source}/${focus.id}` : undefined}
        focus={focus}
        queue={queue}
        findingsAvailable={findingsAvailable}
      />
    </EvidenceLookup>
  );
}
