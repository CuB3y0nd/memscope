type TextPart = { start: number; text: string; match: boolean };
type Range = { start: number; end: number };

// Unicode default folding preserves dotless i and folds Cherokee to uppercase.
function caseFold(character: string): string {
  if (character === "ı") return character;
  if (/\p{Script=Cherokee}/u.test(character)) return character.toUpperCase();
  return character.toLowerCase().toUpperCase().toLowerCase();
}

/**
 * Find literal Unicode case-folded matches and return parts of the original text.
 *
 * A folded match that covers part of an expansion still marks the whole
 * original character. Offsets refer to the displayed text.
 */
export function searchMatchParts(text: string, query: string): TextPart[] {
  const needle = Array.from(query, caseFold).join("");
  if (!needle) return [{ start: 0, text, match: false }];

  let foldedText = "";
  let offset = 0;
  const offsets: Range[] = [];
  for (const character of text) {
    const folded = caseFold(character);
    const end = offset + character.length;
    const original = { start: offset, end };
    for (let index = 0; index < folded.length; index += 1) {
      offsets.push(original);
    }
    foldedText += folded;
    offset = end;
  }

  const matches: Range[] = [];
  for (
    let found = foldedText.indexOf(needle);
    found >= 0;
    found = foldedText.indexOf(needle, found + needle.length)
  ) {
    const first = offsets[found];
    const last = offsets[found + needle.length - 1];
    if (!first || !last) break;
    const previous = matches.at(-1);
    if (previous && previous.end >= first.start) previous.end = last.end;
    else matches.push({ start: first.start, end: last.end });
  }

  return splitAtMatches(text, matches);
}

/** Mark nearby spellings in original text as a display hint for similar results.
 *
 * PostgreSQL ranks the full result. For display, mark words with at least half
 * their trigrams in the query, and only mark numeric words when identical.
 */
export function similarMatchParts(text: string, query: string): TextPart[] {
  const words = /[\p{L}\p{N}][\p{L}\p{N}\p{M}]*/gu;
  const queryWords = new Set(
    Array.from(query.matchAll(words), ([word]) =>
      Array.from(word, caseFold).join(""),
    ),
  );
  const lookup = new Set<string>();
  for (const word of queryWords) {
    if (/\p{N}/u.test(word)) continue;
    for (const trigram of paddedTrigrams(word)) lookup.add(trigram);
  }

  const matches: Range[] = [];
  for (const { 0: word, index: start } of text.matchAll(words)) {
    const folded = Array.from(word, caseFold).join("");
    if (Array.from(folded).length < 3) continue;
    if (/\p{N}/u.test(folded)) {
      if (!queryWords.has(folded)) continue;
    } else {
      const trigrams = paddedTrigrams(folded);
      let shared = 0;
      for (const trigram of trigrams) {
        if (lookup.has(trigram)) shared += 1;
      }
      if (shared * 2 < trigrams.size) continue;
    }
    const end = start + word.length;
    const previous = matches.at(-1);
    if (previous && /^\s+$/u.test(text.slice(previous.end, start)))
      previous.end = end;
    else matches.push({ start, end });
  }
  return splitAtMatches(text, matches);
}

/** Return distinct three-character groups with PostgreSQL-style word padding. */
function paddedTrigrams(word: string): Set<string> {
  const chars = Array.from(`  ${word} `);
  const trigrams = new Set<string>();
  for (let index = 0; index + 2 < chars.length; index += 1) {
    trigrams.add(chars.slice(index, index + 3).join(""));
  }
  return trigrams;
}

/** Preserve the original text while splitting it into marked and unmarked parts. */
function splitAtMatches(text: string, matches: Range[]): TextPart[] {
  const parts: TextPart[] = [];
  let cursor = 0;
  for (const { start, end } of matches) {
    if (cursor < start) {
      parts.push({
        start: cursor,
        text: text.slice(cursor, start),
        match: false,
      });
    }
    parts.push({ start, text: text.slice(start, end), match: true });
    cursor = end;
  }
  if (cursor < text.length) {
    parts.push({ start: cursor, text: text.slice(cursor), match: false });
  }
  return parts;
}
