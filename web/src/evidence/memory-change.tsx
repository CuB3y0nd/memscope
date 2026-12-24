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
}: {
  before: string;
  after: string;
  labels?: [string, string];
}) {
  const { prefix, removed, added, suffix } = replacementSpan(before, after);
  return (
    <div className="memory-change" aria-label="Memory text comparison">
      <div className="memory-change-before">
        <p className="memory-change-label">
          <span aria-hidden="true">−</span> {labels[0]}
        </p>
        <p>
          {prefix}
          {removed && <del>{removed}</del>}
          {suffix}
        </p>
      </div>
      <div className="memory-change-after">
        <p className="memory-change-label">
          <span aria-hidden="true">+</span> {labels[1]}
        </p>
        <p>
          {prefix}
          {added && <ins>{added}</ins>}
          {suffix}
        </p>
      </div>
    </div>
  );
}
