import { skipToken, useQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useEffect, useRef } from "react";
import { readJournal } from "../../journal/client";
import { checkResult } from "../../journal/evidence/check";
import { journalEvent } from "../../journal/evidence/event";
import { version } from "../../journal/evidence/memory";
import {
  referencePath,
  type EvidenceReference,
} from "../../journal/evidence/references";
import { runEvidence } from "../../journal/evidence/run";
import { captureRole, type CaptureSources } from "../../journal/settings";
import { Loading, ReadError } from "../../ui/status";
import { RunCheckButton } from "../../rules/run-check";
import { eventTitle } from "../event-title";
import { CopyEvidenceLink } from "../links";
import { CheckDetail } from "./check-detail";
import { EventDetail } from "./event-detail";
import { MemoryDetail } from "./memory-detail";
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
  setRunPosition,
  close,
}: {
  reference: EvidenceReference;
  registration: CaptureSources | undefined;
  setRunPosition: (position: string | undefined) => void;
  close: () => void;
}) {
  const title = useRef<HTMLHeadingElement>(null);
  const path = referencePath(reference);
  const referenceId = reference.id;
  useEffect(() => {
    title.current?.focus();
  }, [path, referenceId]);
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

  const selected = evidence.data;
  const fixedPosition =
    reference.kind === "run" ? reference.through : undefined;
  const livePosition =
    selected?.kind === "run" ? selected.value.coverage.through : undefined;
  const source =
    selected?.kind === "check"
      ? selected.value.subject.source_id
      : selected?.value.source_id;
  const session =
    selected?.kind === "run"
      ? selected.value.session_id
      : selected?.kind === "event"
        ? selected.value.observation.session_id
        : undefined;

  const invocation =
    selected?.kind === "event" &&
    selected.value.observation.payload.kind === "context_use"
      ? selected.value.observation.payload.invocation_id
      : undefined;

  return (
    <aside className="inspector" aria-label="Evidence Inspector">
      <div className="inspector-head">
        <div>
          <h2 ref={title} tabIndex={-1}>
            Inspector
          </h2>
          <p className="text-muted">
            {kinds[reference.kind]}
            {source && <> · {captureRole(source, registration)}</>}
          </p>
        </div>
        <button
          type="button"
          className="button quiet icon-button"
          onClick={close}
          aria-label="Close Inspector"
        >
          <X size={19} aria-hidden="true" />
        </button>
      </div>
      <div className="inspector-body">
        {fixedPosition !== undefined ? (
          <section
            className="detail-stack"
            aria-label="Run observation position"
          >
            {fixedPosition === null ? (
              <p className="notice error" role="alert">
                This link has an invalid Journal position.
              </p>
            ) : (
              <p className="text-muted">
                Fixed Journal position <strong>{fixedPosition}</strong>.
                Attached content reflects current availability.
              </p>
            )}
            <button
              type="button"
              className="button quiet self-start"
              onClick={() => {
                setRunPosition(undefined);
              }}
            >
              Return to latest
            </button>
          </section>
        ) : (
          livePosition !== undefined && (
            <button
              type="button"
              className="button quiet self-start"
              onClick={() => {
                setRunPosition(livePosition);
              }}
            >
              Pin current Journal position
            </button>
          )
        )}
        {path !== undefined && evidence.isPending && (
          <Loading>Loading selected evidence…</Loading>
        )}
        {evidence.isError && <ReadError error={evidence.error} />}
        {evidence.isSuccess && (
          <>
            {evidence.data.kind === "check" && (
              <CheckDetail key={path} check={evidence.data.value} />
            )}
            {evidence.data.kind === "event" && (
              <>
                {(evidence.data.value.observation.payload.kind ===
                  "task_result" ||
                  evidence.data.value.observation.payload.kind ===
                    "retrieval" ||
                  evidence.data.value.observation.payload.kind ===
                    "context_use" ||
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
                      label: eventTitle(
                        evidence.data.value.observation.payload,
                      ),
                    }}
                  />
                )}
                <EventDetail
                  key={path}
                  event={evidence.data.value}
                  runThrough={
                    reference.kind === "event" ? reference.through : undefined
                  }
                />
              </>
            )}
            {evidence.data.kind === "memory" && (
              <MemoryDetail key={path} version={evidence.data.value} />
            )}
            {evidence.data.kind === "run" && (
              <RunDetail key={path} run={evidence.data.value} />
            )}
            <CopyEvidenceLink
              key={path}
              reference={
                reference.kind === "run" &&
                reference.through === undefined &&
                livePosition !== undefined
                  ? { ...reference, through: livePosition }
                  : reference
              }
            />
            <details className="content-field">
              <summary>Technical reference</summary>
              <dl className="details content-part">
                <div>
                  <dt>Reference ID</dt>
                  <dd>{reference.id}</dd>
                </div>
                {source && (
                  <div>
                    <dt>Source ID</dt>
                    <dd>{source}</dd>
                  </div>
                )}
                {session && (
                  <div>
                    <dt>Session ID</dt>
                    <dd>{session}</dd>
                  </div>
                )}
                {invocation && (
                  <div>
                    <dt>Invocation ID</dt>
                    <dd>{invocation}</dd>
                  </div>
                )}
              </dl>
            </details>
          </>
        )}
      </div>
    </aside>
  );
}
