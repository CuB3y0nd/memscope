import type {
  CheckPreparation,
  CheckPreview,
} from "../../journal/evidence/check";

/** One exact original position from the approved extraction. */
export type ReviewField = CheckPreview["evidence"][number];
/** Text selected from one occurrence, kept relative to its source slot. */
export type Excerpt = { slot: number; text: string };
/** Current operator grant for a single immutable review. */
export type Offer = NonNullable<CheckPreparation["review"]>;
/** An explicit judgment including the possibility of insufficient evidence. */
export type Assessment = "preserved" | "changed" | "unknown";

/** Check byte limits and ambiguous occurrences before disclosing a quote. */
export function quoteError(body: string, quote: string) {
  const offset = body.indexOf(quote);
  if (!quote || offset === -1) return "Choose the exact words in this passage.";
  if (body.lastIndexOf(quote) !== offset)
    return "Include more words to identify one occurrence.";
  if (new TextEncoder().encode(quote).length > 512)
    return "Choose a shorter passage.";
  return undefined;
}

/** Preserve original evidence positions even when empty sections are hidden. */
export function reviewRequest(
  offer: Offer,
  selection: {
    assessment: Assessment | undefined;
    basis: string;
    source: Excerpt | undefined;
    memory: Excerpt | undefined;
    witness: number | undefined;
    share: boolean;
  },
) {
  const { assessment, source, memory, share } = selection;
  const basis = selection.basis.trim();
  if (!assessment || !basis || new TextEncoder().encode(basis).length > 1024)
    return;
  const holds = assessment === "unknown" ? null : assessment === "preserved";
  const witnesses: number[] = [];
  if (holds) {
    if (offer.support === "stored_memory") witnesses.push(0);
    else if (selection.witness !== undefined) witnesses.push(selection.witness);
    else return;
  }
  const proof = {
    request_sha256: offer.request_sha256,
    decisions: [{ holds, basis, witnesses }],
  };
  if (holds !== false || !share) return proof;
  if (!source || !memory) return;
  return {
    ...proof,
    publication: {
      reason: basis,
      source_excerpts: [source],
      write_excerpt: memory.text,
    },
  };
}
