import { expect, test } from "vitest";
import {
  searchMatchParts,
  similarMatchParts,
} from "../../src/features/memories/search-matches";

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

test.each([
  [
    "Director at Huaxin Consulting.",
    "Huaxxin Consulting",
    ["Huaxin Consulting"],
  ],
  [
    "Director at Huaxin Consulting.",
    "Huaxin-Consulting",
    ["Huaxin Consulting"],
  ],
  ["🧪 Straße test", "STRASSE-TEST", ["Straße test"]],
  ["Region West in 2024 and 2025.", "west-2025", ["West", "2025"]],
  ["Li, lin, and Li2.", "Li3!", []],
  ["Original text", "%_", []],
])("marks corresponding words in %j for %j", (text, query, expected) => {
  const parts = similarMatchParts(text, query);
  expect(parts.filter(({ match }) => match).map(({ text }) => text)).toEqual(
    expected,
  );
  expect(parts.map(({ text }) => text).join("")).toBe(text);
});
