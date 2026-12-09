import { expect, test } from "vitest";
import { searchMatchParts } from "../../src/features/memories/search-matches";

test.each([
  ["West and west", "WEST", ["West", "west"]],
  ["Straße and STRAẞE", "strasse", ["Straße", "STRAẞE"]],
  ["Σ ς", "σ", ["Σ", "ς"]],
  ["I i ı", "i", ["I", "i"]],
  ["🧪 100%_real", "%_", ["%_"]],
  ["west northwest west", " west", [" west"]],
  ["ß", "s", ["ß"]],
  ["a <b>quote</b>", "[", []],
  ["Text", "", []],
])("marks literal matches in %j for %j", (text, query, expected) => {
  const parts = searchMatchParts(text, query);
  expect(parts.filter(({ match }) => match).map(({ text }) => text)).toEqual(
    expected,
  );
  expect(parts.map(({ text }) => text).join("")).toBe(text);
});
