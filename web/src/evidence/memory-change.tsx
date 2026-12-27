const words = new Intl.Segmenter(undefined, { granularity: "word" });

function replacementSpan(before: string, after: string) {
  const original = Array.from(words.segment(before), ({ segment }) => segment);
  const corrected = Array.from(words.segment(after), ({ segment }) => segment);
  const width = Math.min(original.length, corrected.length);

  let start = 0;
  while (start < width && original[start] === corrected[start]) {
    start += 1;
  }

  let end = 0;
  while (
    end < width - start &&
    original[original.length - end - 1] ===
      corrected[corrected.length - end - 1]
  ) {
    end += 1;
  }

  return {
    prefix: original.slice(0, start).join(""),
    removed: original.slice(start, original.length - end).join(""),
    added: corrected.slice(start, corrected.length - end).join(""),
    suffix: original.slice(original.length - end).join(""),
  };
}

/** Preview only the changed words on the lineage node. */
export function MemoryDelta({
  before,
  after,
}: {
  before: string;
  after: string;
}) {
  const { removed, added } = replacementSpan(before, after);
  return (
    <div className="lineage-delta" aria-label="Changed wording">
      {removed && (
        <p data-change="removed">
          <span aria-hidden="true">−</span>
          <del>{removed}</del>
        </p>
      )}
      {added && (
        <p data-change="added">
          <span aria-hidden="true">+</span>
          <ins>{added}</ins>
        </p>
      )}
    </div>
  );
}

/** Show exact previous and replacement text, emphasizing the changed span. */
export function MemoryChange({
  before,
  after,
  labels = ["Original memory", "Replacement memory"],
  edits,
}: {
  before: string;
  after: string;
  labels?: [string, string];
  edits?: readonly { before: string; after: string }[];
}) {
  const spans = exactSpans(before, after, edits ?? []) ?? [
    replacementSpan(before, after),
  ];
  return (
    <div className="memory-change" aria-label="Memory text comparison">
      <div className="memory-change-before">
        <p className="memory-change-label">
          <span aria-hidden="true">−</span> {labels[0]}
        </p>
        <p>
          {spans.map(({ prefix, removed, suffix }, index) => (
            <span key={index}>
              {prefix}
              {removed && <del>{removed}</del>}
              {suffix}
            </span>
          ))}
        </p>
      </div>
      <div className="memory-change-after">
        <p className="memory-change-label">
          <span aria-hidden="true">+</span> {labels[1]}
        </p>
        <p>
          {spans.map(({ prefix, added, suffix }, index) => (
            <span key={index}>
              {prefix}
              {added && <ins>{added}</ins>}
              {suffix}
            </span>
          ))}
        </p>
      </div>
    </div>
  );
}

function exactSpans(
  before: string,
  after: string,
  edits: readonly { before: string; after: string }[],
) {
  if (!edits.length) return null;
  const located = edits.map((edit) => ({
    ...edit,
    start: before.indexOf(edit.before),
  }));
  located.sort((a, b) => a.start - b.start);
  const spans = [];
  let end = 0;
  for (const edit of located) {
    if (edit.start < end || edit.start !== before.lastIndexOf(edit.before))
      return null;
    spans.push({
      prefix: before.slice(end, edit.start),
      removed: edit.before,
      added: edit.after,
      suffix: "",
    });
    end = edit.start + edit.before.length;
  }
  const last = spans.at(-1);
  if (!last) return null;
  last.suffix = before.slice(end);
  return spans
    .map(({ prefix, added, suffix }) => prefix + added + suffix)
    .join("") === after
    ? spans
    : null;
}
