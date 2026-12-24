import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { readJournal } from "../../journal/client";
import { memoryUses } from "../../journal/evidence/memory";
import { capturedEvent, capturedRun } from "../../journal/evidence/references";
import { Loading, ReadError } from "../../ui/status";
import { ReceiptTime } from "../activity/receipt-time";
import { EvidenceLink } from "../links";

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

  return (
    <section
      className="lineage-uses"
      aria-label="Recorded uses"
      data-linked={(uses.data?.uses.length ?? 0) > 0}
    >
      <h5>Recorded uses</h5>
      {uses.isPending && <Loading>Loading recorded uses…</Loading>}
      {uses.isError && <ReadError error={uses.error} />}
      {uses.isSuccess && (
        <>
          {uses.data.uses.length === 0 && (
            <p className="text-xs text-muted">
              No verified uses are linked to this version.
            </p>
          )}
          <ul className="lineage-use-list">
            {uses.data.uses.map((use) => (
              <li key={`${use.source_id}/${use.context_event_id}`}>
                <p className="text-xs text-muted">
                  <ReceiptTime value={use.received_at} />
                </p>
                <div className="flex flex-wrap gap-x-3 gap-y-1">
                  <EvidenceLink
                    reference={capturedRun(use.source_id, use.run_id)}
                  >
                    Open run
                  </EvidenceLink>
                  <EvidenceLink
                    reference={capturedEvent(
                      use.source_id,
                      use.context_event_id,
                    )}
                  >
                    Open submitted context
                  </EvidenceLink>
                </div>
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
