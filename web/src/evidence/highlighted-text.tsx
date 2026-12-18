import type { FindingExcerpt } from "../journal/evidence/finding";

/** Render literal evidence, marking only the selection verified by the Journal. */
export function HighlightedText({ excerpt }: { excerpt: FindingExcerpt }) {
  return (
    <>
      {excerpt.earlier && "…"}
      {excerpt.before}
      <mark>{excerpt.highlight}</mark>
      {excerpt.after}
      {excerpt.later && "…"}
    </>
  );
}

/** Present a verified excerpt in the same style across evidence views. */
export function EvidenceQuote({ excerpt }: { excerpt: FindingExcerpt }) {
  return (
    <blockquote className="wrap-anywhere whitespace-pre-wrap">
      <HighlightedText excerpt={excerpt} />
    </blockquote>
  );
}
