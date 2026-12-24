import { useQuery } from "@tanstack/react-query";
import { readJournal } from "../../journal/client";
import { runEvidence } from "../../journal/evidence/run";

const taskPreview = runEvidence.pick({
  start: true,
  result: true,
  contexts: true,
});

/** Share the task's authorized model context and outcome between lineage levels. */
export function useLineageTask(source: string, run: string) {
  return useQuery({
    queryKey: ["use-task", source, run],
    queryFn: ({ signal }) =>
      readJournal(
        `runs/${encodeURIComponent(source)}/${encodeURIComponent(run)}`,
        taskPreview,
        signal,
      ),
  });
}
