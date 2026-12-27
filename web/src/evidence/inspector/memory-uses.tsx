import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { BrainCircuit, ChevronLeft, ChevronRight } from "lucide-react";
import { useState } from "react";
import type { z } from "zod";
import { readJournal } from "../../journal/client";
import { memoryUses } from "../../journal/evidence/memory";
import { Loading, ReadError } from "../../ui/status";
import { ReceiptTime } from "../activity/receipt-time";
import { taskInputPreview } from "../task-input";
import { LineageBranch } from "./lineage-branch";
import { useLineageTask } from "./lineage-task";

const requestsPerPage = 3;
type Use = z.infer<typeof memoryUses>["uses"][number];

function UseRow({ use, version }: { use: Use; version: string }) {
  const { source_id: source, run_id: run } = use;
  const task = useLineageTask(source, run);
  const input = task.data?.start?.input;
  const question =
    (input && taskInputPreview(input)) || "Recorded model request";
  return (
    <li>
      <LineageBranch
        target={{
          kind: "request",
          source,
          run,
          event: use.context_event_id,
          version,
        }}
        label={`Explore model use for ${question}`}
      >
        <span className="lineage-use-text">
          <strong title={question}>{question}</strong>
          <span className="lineage-use-meta">
            {use.session_id && (
              <span title={use.session_id}>{use.session_id}</span>
            )}
            <ReceiptTime value={use.received_at} compact />
          </span>
        </span>
        <ChevronRight size={15} aria-hidden="true" />
      </LineageBranch>
    </li>
  );
}

/** Group uses of one version behind a single edge and retain their exact request links. */
export function RecordedUses({ id }: { id: string }) {
  const [pages, setPages] = useState<string[]>([]);
  const cursor = pages.at(-1);
  const uses = useQuery({
    queryKey: ["uses", id, cursor],
    placeholderData: keepPreviousData,
    queryFn: ({ signal }) => {
      const args = new URLSearchParams({ limit: String(requestsPerPage) });
      if (cursor !== undefined) args.set("after", cursor);
      return readJournal(
        `memory-versions/${encodeURIComponent(id)}/uses?${args.toString()}`,
        memoryUses,
        signal,
      );
    },
  });
  const requests = uses.data?.uses ?? [];
  const next = uses.data?.next_cursor;
  const paginated = Boolean(next || pages.length);
  const newerDisabled = uses.isPlaceholderData || pages.length === 0;
  const olderDisabled = uses.isPlaceholderData || !next;

  return (
    <section
      className="lineage-uses"
      aria-label="Recorded uses"
      aria-busy={uses.isPlaceholderData}
      data-node={requests.length > 0 ? "model-uses" : undefined}
      data-from-use={requests.length > 0 ? "selected" : undefined}
    >
      <header className="lineage-uses-head">
        <h4>
          <BrainCircuit size={15} aria-hidden="true" /> Model Uses
        </h4>
        {uses.isSuccess && (paginated || requests.length > 0) && (
          <span className="lineage-uses-count" aria-live="polite">
            {paginated
              ? `Page ${String(pages.length + 1)}`
              : `${String(requests.length)} ${requests.length === 1 ? "request" : "requests"}`}
          </span>
        )}
      </header>
      {uses.isPending && <Loading>Loading recorded uses…</Loading>}
      {uses.isError && <ReadError error={uses.error} />}
      {uses.isSuccess && requests.length === 0 && (
        <p className="lineage-uses-empty">
          No verified model use for this version.
        </p>
      )}
      {requests.length > 0 && (
        <ul
          className="lineage-use-rows"
          aria-label="Model requests using this version"
          role="list"
        >
          {requests.map((use) => (
            <UseRow
              key={`${use.source_id}/${use.context_event_id}`}
              use={use}
              version={id}
            />
          ))}
        </ul>
      )}
      {paginated && (
        <footer className="lineage-uses-pages">
          <button
            className="button quiet"
            type="button"
            aria-disabled={newerDisabled}
            onClick={() => {
              if (!newerDisabled) setPages(pages.slice(0, -1));
            }}
          >
            <ChevronLeft size={14} aria-hidden="true" /> Newer uses
          </button>
          <button
            className="button quiet"
            type="button"
            aria-disabled={olderDisabled}
            onClick={() => {
              if (next && !olderDisabled) setPages([...pages, next]);
            }}
          >
            Older uses <ChevronRight size={14} aria-hidden="true" />
          </button>
        </footer>
      )}
    </section>
  );
}
