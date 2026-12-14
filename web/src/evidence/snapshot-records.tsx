import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { readJournal } from "../journal/client";
import { journalEvent } from "../journal/evidence/event";
import { capturedEvent } from "../journal/evidence/references";
import { Loading, ReadError, Unknown } from "../ui/status";
import { EvidenceLink } from "./links";

/** Browse the authorized members of the recorded snapshot, with bounded reads. */
export function SnapshotRecords({
  source,
  members,
}: {
  source: string;
  members: string[];
}) {
  const [open, setOpen] = useState(false);
  const [offset, setOffset] = useState(0);
  if (members.length === 0) return null;
  if (members.length === 1 && members[0]) {
    return <SnapshotMember source={source} id={members[0]} />;
  }
  const pageSize = 6;
  return (
    <details
      className="content-field"
      onToggle={(event) => {
        setOpen(event.currentTarget.open);
      }}
    >
      <summary>Browse memories in this snapshot</summary>
      {open && (
        <>
          <ul className="reference-list">
            {members.slice(offset, offset + pageSize).map((id) => (
              <li key={id}>
                <SnapshotMember source={source} id={id} />
              </li>
            ))}
          </ul>
          <div className="flex flex-wrap gap-2">
            <button
              className="button"
              type="button"
              disabled={offset === 0}
              onClick={() => {
                setOffset(offset - pageSize);
              }}
            >
              Previous memories
            </button>
            <button
              className="button"
              type="button"
              disabled={offset + pageSize >= members.length}
              onClick={() => {
                setOffset(offset + pageSize);
              }}
            >
              Next memories
            </button>
          </div>
        </>
      )}
    </details>
  );
}

function SnapshotMember({ source, id }: { source: string; id: string }) {
  const item = useQuery({
    queryKey: ["snapshot-record", source, id],
    queryFn: ({ signal }) =>
      readJournal(
        `events/${encodeURIComponent(source)}/${encodeURIComponent(id)}`,
        journalEvent,
        signal,
      ),
  });
  if (item.isPending) return <Loading>Reading recorded memory…</Loading>;
  if (item.isError) return <ReadError error={item.error} />;
  const { payload } = item.data.observation;
  if (payload.kind !== "state_observed" || payload.members !== undefined) {
    return <Unknown>The snapshot member is unavailable.</Unknown>;
  }
  return (
    <div>
      <p className="line-clamp-3 wrap-anywhere">
        {payload.text ?? "The memory text is unavailable."}
      </p>
      <EvidenceLink reference={capturedEvent(source, id)}>
        View recorded memory
      </EvidenceLink>
    </div>
  );
}
