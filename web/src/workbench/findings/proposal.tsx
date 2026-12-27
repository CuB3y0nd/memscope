import { useQuery } from "@tanstack/react-query";
import { EvidenceLink } from "../../evidence/links";
import { readJournal } from "../../journal/client";
import {
  analystProposal,
  type AnalystProposal,
} from "../../journal/evidence/proposal";
import { capturedEvent } from "../../journal/evidence/references";
import { investigationEvidenceLabels } from "../../evidence/investigation-labels";
import { MemoryDelta } from "../../evidence/memory-change";

/** Read the proposal in the same Finding revision as its investigation status. */
export function useFindingProposal(selection: string, current: boolean) {
  return useQuery({
    enabled: current,
    queryKey: ["findings", selection, "proposal"],
    queryFn: ({ signal }) =>
      readJournal(
        `findings/${selection}/proposal`,
        analystProposal.nullable(),
        signal,
      ),
  });
}

/** Show the proposed edit and the tasks that will test it. */
export function FindingProposal({
  proposal,
  includeTasks,
}: {
  proposal: AnalystProposal;
  includeTasks: boolean;
}) {
  const { affected_task, normal_task, replacement, citations, through, edits } =
    proposal;
  const sources = new Map(
    citations.flatMap(({ origin }) =>
      origin.kind === "recording"
        ? [
            [
              origin.field +
                "/" +
                origin.event.source_id +
                "/" +
                origin.event.event_id,
              origin,
            ] as const,
          ]
        : [],
    ),
  );
  return (
    <section
      className="finding-section finding-proposal wrap-anywhere"
      aria-labelledby="finding-proposal"
    >
      <h2 id="finding-proposal">Proposed Repair</h2>
      {!!edits?.length && (
        <div aria-label="Proposed changes" className="grid gap-2">
          {edits.map((edit) => (
            <MemoryDelta
              key={edit.before}
              before={edit.before}
              after={edit.after}
            />
          ))}
        </div>
      )}
      {replacement && !edits?.length && (
        <div className="grid gap-1.5">
          <h3>Proposed Wording</h3>
          <blockquote className="border-s-2 border-rule ps-3 whitespace-pre-wrap">
            {replacement}
          </blockquote>
        </div>
      )}
      {includeTasks && (
        <dl className="proposal-tasks">
          <div>
            <dt>Affected Task</dt>
            <dd>{affected_task}</dd>
          </div>
          <div>
            <dt>Normal Task</dt>
            <dd>{normal_task}</dd>
          </div>
        </dl>
      )}
      {sources.size > 0 && (
        <nav
          aria-label="Analyst Sources"
          className="flex flex-wrap items-baseline gap-x-4 gap-y-1 text-sm"
        >
          {Array.from(sources, ([key, origin]) => (
            <EvidenceLink
              key={key}
              reference={capturedEvent(
                origin.event.source_id,
                origin.event.event_id,
                through,
              )}
            >
              {investigationEvidenceLabels[origin.field]}
            </EvidenceLink>
          ))}
        </nav>
      )}
    </section>
  );
}
