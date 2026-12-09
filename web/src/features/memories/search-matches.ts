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
