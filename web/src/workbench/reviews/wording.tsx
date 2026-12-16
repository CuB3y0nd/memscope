const words = new Intl.Segmenter(undefined, { granularity: "word" });

/** Highlight words absent from the other copy without reformatting evidence.
 *
 * This cue compares literal wording only. Order and repeated occurrences
 * remain intact. The reviewed verdict is independent of the highlighting.
 */
export function Wording({
  text,
  other,
}: {
  text: string;
  other: string | undefined;
}) {
  if (!other || text === other) return text;

  const shared = new Set<string>();
  for (const { segment, isWordLike } of words.segment(other)) {
    if (isWordLike) shared.add(segment.toLowerCase());
  }
  return Array.from(words.segment(text), ({ index, segment, isWordLike }) =>
    isWordLike && !shared.has(segment.toLowerCase()) ? (
      <mark
        className="rounded-sm font-medium"
        key={index}
        title="Word appears only on this side"
      >
        {segment}
      </mark>
    ) : (
      segment
    ),
  );
}
