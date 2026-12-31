import * as Dialog from "@radix-ui/react-dialog";
import { skipToken, useQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useEffect, useRef } from "react";
import { JournalError, readJournal } from "../../journal/client";
import { checkResult } from "../../journal/evidence/check";
import { journalEvent } from "../../journal/evidence/event";
import type {
  ConversationHighlight,
  FindingDetail,
} from "../../journal/evidence/finding";
import { version } from "../../journal/evidence/memory";
import {
  capturedRun,
  referencePath,
  type EvidenceReference,
} from "../../journal/evidence/references";
import { runEvidence } from "../../journal/evidence/run";
import { captureRole, type CaptureSources } from "../../journal/settings";
import { Loading, ReadError } from "../../ui/status";
import { useMediaQuery } from "../../ui/use-media-query";
import { RunCheckButton } from "../../checks/run/selection";
import { eventTitle } from "../activity/event-title";
import { ReceiptTime } from "../activity/receipt-time";
import { EvidenceLink } from "../links";
import { inconclusiveTitle } from "../finding-title";
import { CheckDetail } from "./check-detail";
import { EventDetail } from "./event/detail";
import { MemoryDetail } from "./memory-detail";
import { EventData } from "./event-data";
import { RunDetail } from "./run-detail";

const kinds = {
  event: "Journal event",
  memory: "Memory version",
  run: "Recorded run",
  check: "Check result",
} as const;

/** Open one immutable reference in a route-backed, shared Inspector. */
export default function Inspector({
  reference,
  registration,
  conversation,
  checkedFinding,
  close,
}: {
  reference: EvidenceReference;
  registration: CaptureSources | undefined;
  conversation: ConversationHighlight | null | undefined;
  checkedFinding: FindingDetail | undefined;
  close: () => void;
}) {
  const narrow = useMediaQuery("(max-width: 960px)");
  const title = useRef<HTMLHeadingElement>(null);
  const path = referencePath(reference);
  const referenceId = reference.id;
  useEffect(() => {
    title.current?.focus();
  }, [narrow, path, referenceId]);
  const evidence = useQuery({
    queryKey: ["inspector", path],
    queryFn:
      path === undefined
        ? skipToken
        : async ({ signal }) => {
            switch (reference.kind) {
              case "check":
                return {
                  kind: reference.kind,
                  value: await readJournal(path, checkResult, signal),
                };
              case "memory":
                return {
                  kind: reference.kind,
                  value: await readJournal(path, version, signal),
                };
              case "run":
                return {
                  kind: reference.kind,
                  value: await readJournal(path, runEvidence, signal),
                };
              case "event":
                return {
                  kind: reference.kind,
                  value: await readJournal(path, journalEvent, signal),
                };
            }
          },
  });

  const selected = evidence.isSuccess ? evidence.data : undefined;
  const event = selected?.kind === "event" ? selected.value : undefined;
  const payload = event?.observation.payload;
  const invalidPosition =
    reference.kind === "run" &&
    reference.through !== undefined &&
    (reference.through === null ||
      (evidence.error instanceof JournalError &&
        evidence.error.code === "invalid_evidence_request"));
  const source =
    selected?.kind === "check"
      ? selected.value.subject.source_id
      : selected?.value.source_id;

  const panel = (
    <aside className="inspector" aria-label="Evidence Inspector">
      <div className="inspector-head">
        <div>
          <h2 ref={title} tabIndex={-1}>
            {selected?.kind === "check" &&
            selected.value.outcome === "inconclusive"
              ? inconclusiveTitle(selected.value)
              : payload
                ? eventTitle(payload)
                : kinds[reference.kind]}
          </h2>
          {event ? (
            <p className="text-muted">
              <ReceiptTime value={event.received_at} />
              {event.observation.session_id && (
                <> · {event.observation.session_id}</>
              )}
            </p>
          ) : source ? (
            <p className="text-muted">{captureRole(source, registration)}</p>
          ) : null}
        </div>
        <div className="inspector-actions">
          {selected?.kind === "event" && (
            <EventData key={path} record={selected.value} />
          )}
          {selected?.kind === "memory" && (
            <EventData
              key={path}
              record={{
                source: selected.value.source_id,
                id: selected.value.captured_by,
              }}
            />
          )}
          <button
            type="button"
            className="button quiet icon-button"
            onClick={close}
            aria-label="Close Inspector"
          >
            <X size={19} aria-hidden="true" />
          </button>
        </div>
      </div>
      <div className="inspector-body">
        {invalidPosition && (
          <div className="detail-stack">
            <p className="notice error" role="alert">
              This link has an invalid saved position.
            </p>
            <EvidenceLink
              reference={capturedRun(reference.source, reference.id)}
            >
              Open current task
            </EvidenceLink>
          </div>
        )}
        {reference.kind === "run" &&
          reference.through &&
          evidence.isSuccess && (
            <p className="text-muted">Viewing this run at a saved point.</p>
          )}
        {path !== undefined && evidence.isPending && (
          <Loading>Loading selected evidence…</Loading>
        )}
        {evidence.isError && !invalidPosition && (
          <ReadError error={evidence.error} />
        )}
        {evidence.isSuccess && (
          <div className="detail-stack" key={path}>
            {evidence.data.kind === "check" && (
              <CheckDetail key={path} check={evidence.data.value} />
            )}
            {evidence.data.kind === "event" && (
              <>
                <EventDetail
                  key={path}
                  event={evidence.data.value}
                  conversation={conversation}
                  checkedFinding={checkedFinding}
                  runThrough={
                    reference.kind === "event" ? reference.through : undefined
                  }
                />
                {reference.kind === "event" &&
                  reference.through === undefined &&
                  (evidence.data.value.observation.payload.kind ===
                    "task_result" ||
                    evidence.data.value.observation.payload.kind ===
                      "retrieval" ||
                    evidence.data.value.observation.payload.kind ===
                      "context_use" ||
                    (evidence.data.value.observation.payload.kind ===
                      "mutation" &&
                      evidence.data.value.observation.payload.change ===
                        "write") ||
                    (evidence.data.value.observation.payload.kind ===
                      "state_observed" &&
                      evidence.data.value.observation.payload.members !==
                        undefined)) && (
                    <RunCheckButton
                      key={evidence.data.value.observation.event_id}
                      entry={{
                        subject: {
                          source_id: evidence.data.value.source_id,
                          event_id: evidence.data.value.observation.event_id,
                        },
                        kind: evidence.data.value.observation.payload.kind,
                      }}
                    />
                  )}
              </>
            )}
            {evidence.data.kind === "memory" && (
              <MemoryDetail key={path} version={evidence.data.value} />
            )}
            {evidence.data.kind === "run" && (
              <RunDetail key={path} run={evidence.data.value} />
            )}
          </div>
        )}
      </div>
    </aside>
  );

  if (!narrow) return panel;

  return (
    <Dialog.Root
      open
      onOpenChange={(open) => {
        if (!open) close();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="sheet-overlay inspector-sheet-overlay" />
        <Dialog.Content
          className="sheet inspector-sheet"
          aria-describedby={undefined}
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            title.current?.focus();
          }}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
          }}
        >
          <Dialog.Title className="sr-only">Evidence Inspector</Dialog.Title>
          {panel}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
