import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { z } from "zod";
import { readJournal } from "../../journal/client";
import { memoryUses } from "../../journal/evidence/memory";
import { capturedEvent } from "../../journal/evidence/references";
import { runEvidence } from "../../journal/evidence/run";
import { Loading, ReadError } from "../../ui/status";
import { ReceiptTime } from "../activity/receipt-time";
import { EvidenceLink } from "../links";
import { taskInputPreview } from "../task-input";
import { LineageFork } from "./lineage-connector";

const taskPreview = runEvidence.pick({
  start: true,
  result: true,
  contexts: true,
});
type Use = z.infer<typeof memoryUses>["uses"][number];

/** Context proves the request received this version. A result shows what the task returned. */
function UsedByTask({ use, version }: { use: Use; version: string }) {
  const { source_id: source, run_id: run } = use;
  const task = useQuery({
    queryKey: ["use-task", source, run],
    queryFn: ({ signal }) =>
      readJournal(
        `runs/${encodeURIComponent(source)}/${encodeURIComponent(run)}`,
        taskPreview,
        signal,
      ),
  });
  if (!task.isSuccess) return null;
  const input = task.data.start?.input;
  const question = input ? taskInputPreview(input) : undefined;
  const result = task.data.result;
  const context = task.data.contexts.find(
    (item) => item.event_id === use.context_event_id,
  );
  const origin = context?.memories
    .flatMap((memory) => memory.sources)
    .find((item) => item?.version_id === version);
  return (
    <div className="lineage-task">
      {question && (
        <p className="line-clamp-2 font-semibold wrap-anywhere">{question}</p>
      )}
      {origin && (
        <div
          className="lineage-use-route"
          aria-label="Verified route to model input"
        >
          <EvidenceLink
            reference={capturedEvent(origin.source_id, origin.event_id)}
          >
            Recall #{origin.position + 1}
          </EvidenceLink>
          <span aria-hidden="true">→</span>
          <span>Model input</span>
        </div>
      )}
      {typeof result?.output === "string" && result.output && (
        <div className="lineage-answer">
          <EvidenceLink reference={capturedEvent(source, result.event_id)}>
            Recorded answer
          </EvidenceLink>
          <p className="line-clamp-5 wrap-anywhere">{result.output}</p>
        </div>
      )}
    </div>
  );
}

/** Read one bounded page of model requests linked to the exact memory version. */
export function RecordedUses({ id }: { id: string }) {
  const [cursor, setCursor] = useState<string>();
  const uses = useQuery({
    queryKey: ["uses", id, cursor],
    queryFn: ({ signal }) => {
      const args = new URLSearchParams({ limit: "8" });
      if (cursor !== undefined) args.set("after", cursor);
      return readJournal(
        `memory-versions/${encodeURIComponent(id)}/uses?${args.toString()}`,
        memoryUses,
        signal,
      );
    },
  });
  const sessions = new Map<string | null, Use[]>();
  for (const use of uses.data?.uses ?? []) {
    const group = sessions.get(use.session_id);
    if (group) group.push(use);
    else sessions.set(use.session_id, [use]);
  }

  return (
    <section
      className="lineage-uses"
      aria-label="Recorded uses"
      data-fork={sessions.size === 2}
    >
      <h4>{sessions.size > 0 ? "Used in Model Requests" : "Model Use"}</h4>
      {sessions.size === 2 && <LineageFork />}
      {uses.isPending && <Loading>Loading recorded uses…</Loading>}
      {uses.isError && <ReadError error={uses.error} />}
      {uses.isSuccess && (
        <>
          {uses.data.uses.length === 0 && (
            <p className="text-xs text-muted">
              No verified uses are linked to this version.
            </p>
          )}
          <ul
            className="lineage-use-list"
            aria-label="Sessions using this version"
            role="list"
          >
            {[...sessions].map(([session, requests], groupIndex) => (
              <li key={session ?? ""}>
                <p className="lineage-session" title={session ?? undefined}>
                  {session ?? "Session not recorded"}
                </p>
                {requests.map((use, requestIndex) => (
                  <div key={use.context_event_id} className="lineage-use">
                    {groupIndex < 2 && requestIndex === 0 && (
                      <UsedByTask use={use} version={id} />
                    )}
                    <div className="lineage-use-link">
                      <EvidenceLink
                        reference={capturedEvent(
                          use.source_id,
                          use.context_event_id,
                        )}
                      >
                        Open submitted context
                      </EvidenceLink>
                      <ReceiptTime value={use.received_at} compact />
                    </div>
                  </div>
                ))}
              </li>
            ))}
          </ul>
          {uses.data.next_cursor && (
            <button
              className="button quiet"
              onClick={() => {
                setCursor(uses.data.next_cursor ?? undefined);
              }}
            >
              Older uses
            </button>
          )}
        </>
      )}
    </section>
  );
}
