import { expect, test } from "vitest";
import { readWorkbenchSearch } from "../../../src/workbench/location";
import { answerEffect } from "../../../src/workbench/reviews/conclusions";

test("a review link does not reuse an unrelated finding or inspector", () => {
  const review = "ac1cd778-8d6f-459c-81dc-2dd2a5349923";
  expect(
    readWorkbenchSearch({
      review,
      view: "activity",
      finding: "another/1",
      kind: "run",
      id: "unrelated",
      source: "backend",
    }),
  ).toEqual({ review });
  expect(readWorkbenchSearch({ review: "../../checks" })).not.toHaveProperty(
    "review",
  );
});

test("absence refers only to the primary requests on the original copy", () => {
  expect(
    answerEffect({
      tested: 2,
      exposed: 0,
      repeated: 0,
      repair: "not_exercised",
    }),
  ).toBe("No primary prompt included the original memory");
});
