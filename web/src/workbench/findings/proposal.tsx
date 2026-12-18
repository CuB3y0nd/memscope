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
import { investigationEvidenceLabels } from "./investigation-labels";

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
  const { hypothesis, test, prediction, replacement, citations, through } =
    result.data;
  const sources = new Map(
    citations.map(({ origin }) => [sourceKey(origin), origin]),
  );
  return (
    <section
      className="detail-stack border-t border-rule pt-4 wrap-anywhere"
      aria-label="Analyst hypothesis"
    >
      <div className="flex flex-wrap items-center gap-2">
        <h3>Analyst hypothesis</h3>
        <span className="rounded-md border border-rule px-2 py-0.5 text-xs text-muted">
          Cause not confirmed
        </span>
      </div>
      <p className="whitespace-pre-wrap">{hypothesis}</p>
      {replacement && (
        <div className="detail-stack">
          <h4 className="font-medium">Suggested wording</h4>
          <blockquote className="border-l-2 border-rule pl-3 whitespace-pre-wrap">
            {replacement}
          </blockquote>
        </div>
      )}
      <details className="content-field">
        <summary>How to test this hypothesis</summary>
        <div className="content-part detail-stack">
          <p>{test}</p>
          <h4 className="font-medium">Expected difference</h4>
          <p>{prediction}</p>
        </div>
      </details>
      <nav
        aria-label="Analyst sources"
        className="flex flex-wrap items-center gap-x-4 gap-y-1"
      >
        <span className="text-muted">Based on</span>
        {Array.from(sources, ([key, origin]) => (
          <Source
            key={key}
            origin={origin}
            through={through}
            selection={selection}
          />
        ))}
      </nav>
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
          to="/workbench"
          search={{ view: "summary", finding: selection }}
          hash="finding-assessment"
        >
          Published review
        </Link>
      );
    case "comparison":
      return (
        <Link
          className="evidence-link"
          to="/workbench"
          search={{ view: "verification", finding: selection }}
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
