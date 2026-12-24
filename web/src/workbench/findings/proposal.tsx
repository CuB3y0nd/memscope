import { Disclosure } from "../../ui/disclosure";
import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { EvidenceLink } from "../../evidence/links";
import { readJournal } from "../../journal/client";
import {
  analystProposal,
  type ProposalOrigin,
} from "../../journal/evidence/proposal";
import { capturedEvent } from "../../journal/evidence/references";
import { ReadError } from "../../ui/status";
import { investigationEvidenceLabels } from "../../evidence/investigation-labels";

/** Only display a suggestion returned by the authorized read. Never infer a repair from a proposal. */
export function FindingProposal({ selection }: { selection: string }) {
  const result = useQuery({
    queryKey: ["findings", selection, "proposal"],
    queryFn: ({ signal }) =>
      readJournal(
        `findings/${selection}/proposal`,
        analystProposal.nullable(),
        signal,
      ),
  });
  if (result.isError) return <ReadError error={result.error} />;
  if (!result.data) return null;
  const {
    hypothesis,
    affected_task,
    normal_task,
    prediction,
    replacement,
    citations,
    through,
  } = result.data;
  const sources = new Map(
    citations.map(({ origin }) => [sourceKey(origin), origin]),
  );
  return (
    <section
      className="finding-hypothesis wrap-anywhere"
      aria-labelledby="finding-hypothesis"
    >
      <h2 id="finding-hypothesis">Analyst Hypothesis</h2>
      <p className="finding-rationale">{hypothesis}</p>
      <Disclosure label="Experiment Proposal">
        <div className="proposal-details">
          <dl className="grid gap-3 sm:grid-cols-2">
            <div>
              <dt className="text-sm font-medium text-muted">Affected Task</dt>
              <dd className="mt-1 whitespace-pre-wrap">{affected_task}</dd>
            </div>
            <div>
              <dt className="text-sm font-medium text-muted">Normal Task</dt>
              <dd className="mt-1 whitespace-pre-wrap">{normal_task}</dd>
            </div>
          </dl>
          {replacement && (
            <div className="detail-stack">
              <h3 className="text-sm font-medium">Proposed Wording</h3>
              <blockquote className="border-s-2 border-rule ps-3 whitespace-pre-wrap">
                {replacement}
              </blockquote>
            </div>
          )}
          <div className="detail-stack">
            <h3 className="text-sm font-medium">Expected Effect</h3>
            <p className="max-w-[72ch]">{prediction}</p>
          </div>
          {sources.size > 0 && (
            <nav
              aria-label="Analyst Sources"
              className="flex flex-wrap items-baseline gap-x-4 gap-y-1 text-sm"
            >
              {Array.from(sources, ([key, origin]) => (
                <Source
                  key={key}
                  origin={origin}
                  through={through}
                  selection={selection}
                />
              ))}
            </nav>
          )}
        </div>
      </Disclosure>
    </section>
  );
}

function sourceKey(origin: ProposalOrigin): string {
  switch (origin.kind) {
    case "review":
      return origin.kind;
    case "recording":
      return origin.field;
    case "comparison":
      return origin.reference.id;
  }
}

function Source({
  origin,
  through,
  selection,
}: {
  origin: ProposalOrigin;
  through: string;
  selection: string;
}) {
  switch (origin.kind) {
    case "review":
      return (
        <Link
          className="evidence-link"
          to="/findings"
          search={{ finding: selection }}
          hash="finding-assessment"
        >
          Published review
        </Link>
      );
    case "comparison":
      return (
        <Link
          className="evidence-link"
          to="/findings"
          search={{ finding: selection }}
          hash={`comparison-${origin.reference.id}`}
        >
          Published comparison
        </Link>
      );
    case "recording":
      return (
        <EvidenceLink
          reference={capturedEvent(
            origin.event.source_id,
            origin.event.event_id,
            through,
          )}
        >
          {investigationEvidenceLabels[origin.field]}
        </EvidenceLink>
      );
  }
}
