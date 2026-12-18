import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useCsrf } from "../../app/session-context";
import { investigationEvidenceLabels } from "../../evidence/investigation-labels";
import { EvidenceLink } from "../../evidence/links";
import { readJournal } from "../../journal/client";
import { investigationPreview } from "../../journal/evidence/investigation";
import { capturedEvent } from "../../journal/evidence/references";
import { Loading, ReadError, Unknown } from "../../ui/status";

/** Open the evidence preview on demand without dispatching a model. */
export function FindingInvestigation({ selection }: { selection: string }) {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="content-field"
      onToggle={(event) => {
        setOpen(event.currentTarget.open);
      }}
    >
      <summary>Analyst evidence</summary>
      {open && <EvidencePreview selection={selection} />}
    </details>
  );
}

function EvidencePreview({ selection }: { selection: string }) {
  const csrf = useCsrf();
  const cache = useQueryClient();
  const path = `findings/${selection}/investigation`;
  const queryKey = ["investigation-preview", selection];
  const preview = useQuery({
    queryKey,
    queryFn: ({ signal }) =>
      readJournal(path, investigationPreview.nullable(), signal),
  });
  const prepare = useMutation({
    mutationFn: () =>
      readJournal(
        path,
        investigationPreview,
        new AbortController().signal,
        {},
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
  return (
    <div className="content-part detail-stack">
      <p className="whitespace-pre-wrap wrap-anywhere">{data.question}</p>
      {!data.prepared && (
        <p className="text-sm text-muted">
          Preparation saves this evidence in the Journal. It does not send a
          model request.
        </p>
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
          Only the question and finding reference are included initially.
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
          disabled={prepare.isPending}
          onClick={() => {
            prepare.mutate();
          }}
        >
          {prepare.isPending ? "Preparing…" : "Prepare investigation"}
        </button>
      )}
      {prepare.isError && <ReadError error={prepare.error} />}
    </div>
  );
}
