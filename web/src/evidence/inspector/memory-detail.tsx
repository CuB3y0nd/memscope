import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { readJournal } from "../../journal/client";
import {
  memoryHead,
  memoryUses,
  type Version,
} from "../../journal/evidence/memory";
import {
  capturedEvent,
  capturedMemory,
  capturedRun,
} from "../../journal/evidence/references";
import { Loading, ReadError, Unknown } from "../../ui/status";
import { RecordedText } from "./content";
import { ReceiptTime } from "../activity/receipt-time";
import { EvidenceLink } from "../links";

const unknownHead = {
  no_verified_baseline: "No verified current snapshot is available.",
  unordered_writes: "The native order of observed versions is unknown.",
  unverified_after_snapshot:
    "Later observations may affect the verified snapshot.",
};

/** Show historical content and distinguish separate current-state and use evidence. */
export function MemoryDetail({ version }: { version: Version }) {
  const head = useQuery({
    queryKey: ["head", version.version_id],
    queryFn: ({ signal }) =>
      readJournal(
        `memory-versions/${encodeURIComponent(version.version_id)}/head`,
        memoryHead,
        signal,
      ),
  });

  return (
    <div className="detail-stack">
      <section>
        <h3>Observed version</h3>
        <RecordedText text={version.text} />
        <details className="content-field">
          <summary>Backend record details</summary>
          <dl className="details">
            <div>
              <dt>Backend record ID</dt>
              <dd>{version.native_id}</dd>
            </div>
            <div>
              <dt>Created</dt>
              <dd>{version.native_times?.created_at ?? "Unobserved"}</dd>
            </div>
            <div>
              <dt>Modified</dt>
              <dd>{version.native_times?.updated_at ?? "Unobserved"}</dd>
            </div>
          </dl>
        </details>
        <EvidenceLink
          reference={capturedEvent(version.source_id, version.captured_by)}
        >
          Open capture event
        </EvidenceLink>
      </section>
      {version.previous_version_id && (
        <section>
          <h4>Verified version transition</h4>
          <div
            className="relation"
            role="group"
            aria-label="Previous version was followed by this version"
          >
            <EvidenceLink
              reference={capturedMemory(version.previous_version_id)}
            >
              Previous version
            </EvidenceLink>
            <svg viewBox="0 0 39 14" aria-hidden="true">
              <path d="M1 7h35m-6-5 6 5-6 5" />
            </svg>
            <span>This version</span>
          </div>
        </section>
      )}
      <section aria-label="Current state">
        <h4>Current state</h4>
        {head.isPending && <Loading>Loading current state…</Loading>}
        {head.isError && <ReadError error={head.error} />}
        {head.isSuccess && (
          <>
            {head.data.status === "known_at_snapshot" ? (
              <p className="text-accent">Known at snapshot</p>
            ) : (
              <Unknown>
                <strong>Unknown.</strong> {unknownHead[head.data.reason]}
              </Unknown>
            )}
            {head.data.snapshot && (
              <div>
                <p className="text-muted">
                  Verified at {head.data.snapshot.captured_at}
                </p>
                <EvidenceLink
                  reference={capturedEvent(
                    head.data.snapshot.event.source_id,
                    head.data.snapshot.event.event_id,
                  )}
                >
                  Open verified snapshot
                </EvidenceLink>
              </div>
            )}
            {head.data.status === "unknown" && head.data.deletion && (
              <EvidenceLink
                reference={capturedEvent(
                  head.data.deletion.source_id,
                  head.data.deletion.event_id,
                )}
              >
                Open recorded deletion
              </EvidenceLink>
            )}
          </>
        )}
      </section>
      <RecordedUses id={version.version_id} />
    </div>
  );
}

function RecordedUses({ id }: { id: string }) {
  const uses = useInfiniteQuery({
    queryKey: ["uses", id],
    queryFn: ({ signal, pageParam }) => {
      const args = new URLSearchParams({ limit: "8" });
      if (pageParam !== undefined) args.set("after", pageParam);
      return readJournal(
        `memory-versions/${encodeURIComponent(id)}/uses?${args.toString()}`,
        memoryUses,
        signal,
      );
    },
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (page) => page.next_cursor ?? undefined,
  });
  const pages = uses.data?.pages ?? [];
  const recorded = pages.flatMap((page) => page.uses);
  const through = pages[0]?.through;

  return (
    <section aria-label="Recorded uses">
      <h4>Recorded uses</h4>
      {uses.isPending && <Loading>Loading recorded uses…</Loading>}
      {uses.isError && <ReadError error={uses.error} />}
      {uses.isSuccess && recorded.length === 0 && (
        <Unknown>No verified uses are linked to this version.</Unknown>
      )}
      {pages.length > 0 && (
        <>
          <ul className="reference-list">
            {recorded.map((use) => (
              <li key={`${use.source_id}/${use.context_event_id}`}>
                <p className="text-muted">
                  <ReceiptTime value={use.received_at} />
                </p>
                <div className="flex flex-wrap gap-3">
                  <EvidenceLink
                    reference={capturedRun(use.source_id, use.run_id, through)}
                  >
                    Open run
                  </EvidenceLink>
                  <EvidenceLink
                    reference={capturedEvent(
                      use.source_id,
                      use.context_event_id,
                      through,
                    )}
                  >
                    Open submitted context
                  </EvidenceLink>
                </div>
              </li>
            ))}
          </ul>
          {uses.hasNextPage ? (
            <button
              className="button"
              disabled={uses.isFetchingNextPage}
              onClick={() => void uses.fetchNextPage()}
            >
              {uses.isFetchingNextPage ? "Loading older uses…" : "Older uses"}
            </button>
          ) : (
            recorded.length > 0 && (
              <p className="text-muted">
                All recorded uses through Journal position {through} are shown.
              </p>
            )
          )}
        </>
      )}
    </section>
  );
}
