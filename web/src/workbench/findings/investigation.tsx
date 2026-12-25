import { SelectField } from "../../ui/select-field";
import { Disclosure } from "../../ui/disclosure";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useCsrf } from "../../app/session-context";
import { investigationEvidenceLabels } from "../../evidence/investigation-labels";
import { EvidenceLink } from "../../evidence/links";
import { describeTaskInput } from "../../evidence/task-input";
import { readJournal } from "../../journal/client";
import { investigationPreview } from "../../journal/evidence/investigation";
import { capturedEvent } from "../../journal/evidence/references";
import { Loading, ReadError, Unknown } from "../../ui/status";

function taskKey(task: { source_id: string; event_id: string }) {
  return JSON.stringify([task.source_id, task.event_id]);
}

/** Open the evidence preview on demand without dispatching a model. */
export function FindingInvestigation({ selection }: { selection: string }) {
  const [open, setOpen] = useState(false);
  return (
    <Disclosure
      className="content-field"
      onOpenChange={setOpen}
      label="Prepare Investigation"
    >
      {open && <EvidencePreview selection={selection} />}
    </Disclosure>
  );
}

function EvidencePreview({ selection }: { selection: string }) {
  const csrf = useCsrf();
  const cache = useQueryClient();
  const path = `findings/${selection}/investigation`;
  const [selectedTask, setSelectedTask] = useState("");
  const queryKey = ["investigation-preview", selection];
  const preview = useQuery({
    queryKey,
    queryFn: ({ signal }) =>
      readJournal(path, investigationPreview.nullable(), signal),
  });
  const prepare = useMutation({
    mutationFn: (taskResult?: { source_id: string; event_id: string }) =>
      readJournal(
        path,
        investigationPreview,
        new AbortController().signal,
        taskResult ? { task_result: taskResult } : {},
        csrf,
      ),
    onSuccess: (prepared) => {
      cache.setQueryData(queryKey, prepared);
    },
  });
  if (preview.isPending)
    return <Loading>Reading the investigation settings…</Loading>;
  if (preview.isError) return <ReadError error={preview.error} />;
  if (!preview.data)
    return (
      <Unknown>This finding has no approved investigation settings.</Unknown>
    );
  const { data } = preview;
  const task = data.available_tasks.find(
    ({ result }) => taskKey(result) === selectedTask,
  );
  const selectionMissing = selectedTask !== "" && task === undefined;
  return (
    <div className="content-part detail-stack">
      <p className="whitespace-pre-wrap wrap-anywhere">{data.question}</p>
      {!data.prepared && data.available_tasks.length > 0 && (
        <label className="grid gap-1">
          <span className="font-medium">Investigate a recorded answer</span>
          <SelectField
            label="Investigate a recorded answer"
            value={selectedTask}
            onValueChange={setSelectedTask}
            options={[
              { value: "", label: "Start from the memory write" },
              ...(selectionMissing
                ? [{ value: selectedTask, label: "Answer unavailable" }]
                : []),
              ...data.available_tasks.map(({ result, input, recorded_at }) => ({
                value: taskKey(result),
                label:
                  ((input && describeTaskInput(input).request) ??
                    "Recorded task") +
                  " · " +
                  new Date(recorded_at).toLocaleString(),
              })),
            ]}
          />
        </label>
      )}
      {task && (
        <EvidenceLink
          reference={capturedEvent(
            task.result.source_id,
            task.result.event_id,
            data.through,
          )}
        >
          View selected answer
        </EvidenceLink>
      )}
      {data.focused_task && (
        <div>
          <p className="font-medium">Selected answer</p>
          <EvidenceLink
            reference={capturedEvent(
              data.focused_task.result.source_id,
              data.focused_task.result.event_id,
              data.through,
            )}
          >
            {data.focused_task.input
              ? (describeTaskInput(data.focused_task.input).request ??
                "Open answer")
              : "Open answer"}
          </EvidenceLink>
        </div>
      )}
      {data.initial_evidence.length > 0 ? (
        <ul className="divide-y divide-rule">
          {data.initial_evidence.map(({ kind, text, event, truncated }) => (
            <li key={kind} className="grid gap-1 py-2">
              <p className="font-medium">{investigationEvidenceLabels[kind]}</p>
              {text ? (
                <p className="wrap-anywhere whitespace-pre-wrap">
                  {text}
                  {truncated && "…"}
                </p>
              ) : (
                <Unknown>No verified evidence is available.</Unknown>
              )}
              {event && (
                <EvidenceLink
                  reference={capturedEvent(
                    event.source_id,
                    event.event_id,
                    data.through,
                  )}
                >
                  Open recording
                </EvidenceLink>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-muted">
          No recorded passages are included at the start.
        </p>
      )}
      {data.prepared ? (
        <p className="text-muted" role="status">
          Evidence prepared. Model execution requires a separate approved
          runtime and budget.
        </p>
      ) : (
        <button
          className="button self-start"
          type="button"
          disabled={prepare.isPending || selectionMissing}
          onClick={() => {
            prepare.mutate(task?.result);
          }}
        >
          {prepare.isPending ? "Preparing…" : "Prepare investigation"}
        </button>
      )}
      {prepare.isError && <ReadError error={prepare.error} />}
    </div>
  );
}
