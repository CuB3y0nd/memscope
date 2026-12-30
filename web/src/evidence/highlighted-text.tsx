import type { FindingExcerpt } from "../journal/evidence/finding";

/** Render literal evidence, marking only the selection verified by the Journal. */
export function HighlightedText({ excerpt }: { excerpt: FindingExcerpt }) {
  const wholePassage =
    !excerpt.earlier &&
    !excerpt.later &&
    !(excerpt.before + excerpt.after).trim();
  return (
    <>
      {excerpt.earlier && "…"}
      {excerpt.before}
      <mark className={wholePassage ? "evidence-passage" : undefined}>
        {excerpt.highlight}
      </mark>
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
