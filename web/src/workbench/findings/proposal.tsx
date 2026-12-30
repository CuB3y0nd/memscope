import { useQuery } from "@tanstack/react-query";
import { EvidenceLink } from "../../evidence/links";
import { useObservation } from "../../evidence/observation";
import { readJournal } from "../../journal/client";
import {
  analystProposal,
  type AnalystProposal,
  type ProposalOrigin,
} from "../../journal/evidence/proposal";
import { capturedEvent } from "../../journal/evidence/references";
import {
  findingPath,
  type FindingDetail,
} from "../../journal/evidence/finding";
import { investigationEvidenceLabels } from "../../evidence/investigation-labels";
import { MemoryChange, MemoryDelta } from "../../evidence/memory-change";
import { useFindingEvidence } from "./use-evidence";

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
  finding,
}: {
  proposal: AnalystProposal;
  includeTasks: boolean;
  finding: FindingDetail["finding"];
}) {
  const {
    affected_task,
    normal_task,
    replacement,
    citations,
    through,
    edits,
    related_edits = [],
  } = proposal;
  const { subject } = finding;
  const { data: checked } = useFindingEvidence(findingPath(finding));
  const original = useObservation(
    subject.source_id,
    subject.event_id,
    Boolean(replacement),
  );
  const payload = original.data?.observation.payload;
  const before =
    payload?.kind === "mutation" && payload.change === "write"
      ? payload.text
      : null;
  const sources = new Map<
    string,
    Extract<ProposalOrigin, { kind: "recording" | "repair_companion" }>
  >();
  for (const { origin } of citations) {
    if (origin.kind !== "recording" && origin.kind !== "repair_companion")
      continue;
    const key = origin.event.source_id + "/" + origin.event.event_id;
    if (!sources.has(key) || origin.field === "source_message") {
      sources.set(key, origin);
    }
  }
  return (
    <section
      className="finding-section finding-proposal wrap-anywhere"
      aria-labelledby="finding-proposal"
    >
      <h2 id="finding-proposal">Proposed Repair</h2>
      {typeof before === "string" && replacement && (
        <MemoryChange before={before} after={replacement} edits={edits ?? []} />
      )}
      {typeof before !== "string" && !!edits?.length && (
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
      {!original.isPending &&
        typeof before !== "string" &&
        replacement &&
        !edits?.length && (
          <div className="grid gap-1.5">
            <h3>Replacement Memory</h3>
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
      {related_edits.map((edit) => (
        <RelatedProposal
          key={JSON.stringify(edit.subject)}
          edit={edit}
          through={through}
        />
      ))}
      {sources.size > 0 && (
        <nav
          aria-label="Analyst Sources"
          className="flex flex-wrap items-baseline gap-x-4 gap-y-1 text-sm"
        >
          {Array.from(sources, ([key, origin]) => {
            const isCheckedSource =
              origin.field === "source_message" &&
              checked?.extraction.source_id === origin.event.source_id &&
              checked.extraction.event_id === origin.event.event_id;
            const earlier =
              isCheckedSource &&
              checked.conversation?.field === "extraction_recent_messages";
            return (
              <EvidenceLink
                key={key}
                reference={capturedEvent(
                  origin.event.source_id,
                  origin.event.event_id,
                  isCheckedSource ? finding.through : through,
                )}
              >
                {earlier
                  ? "Earlier User Message"
                  : investigationEvidenceLabels[origin.field]}
              </EvidenceLink>
            );
          })}
        </nav>
      )}
    </section>
  );
}

function RelatedProposal({
  edit,
  through,
}: {
  edit: NonNullable<AnalystProposal["related_edits"]>[number];
  through: string;
}) {
  const { source_id, event_id } = edit.subject;
  const original = useObservation(source_id, event_id);
  const payload = original.data?.observation.payload;
  return (
    <div className="grid min-w-0 gap-2">
      <EvidenceLink reference={capturedEvent(source_id, event_id, through)}>
        Open Related Memory Write
      </EvidenceLink>
      {payload?.kind === "mutation" &&
      payload.change === "write" &&
      payload.text ? (
        <MemoryChange before={payload.text} after={edit.replacement} />
      ) : (
        <blockquote className="border-s-2 border-rule ps-3 whitespace-pre-wrap">
          {edit.replacement}
        </blockquote>
      )}
    </div>
  );
}
