import { describe, expect, it } from "vitest";
import { sourceCoverage } from "../../../src/journal/evidence/coverage";
import { runEvidence } from "../../../src/journal/evidence/run";
import {
  journalPosition,
  producerSequence,
} from "../../../src/journal/evidence/schema";

describe("recorded evidence wire", () => {
  it("preserves wide decimal positions and rejects noncanonical and overflowing values", () => {
    expect(journalPosition.parse("9223372036854775807")).toBe(
      "9223372036854775807",
    );
    for (const value of [9, "09", "-1", "9223372036854775808"])
      expect(journalPosition.safeParse(value).success).toBe(false);
  });

  it("keeps numbered capture gaps separate from events and represents uncertain delivery", () => {
    const identity = "836de1cf-662c-45d3-9cad-8f333a04d1a9";
    const report = {
      gap_id: identity,
      producer_id: identity,
      producer_epoch: identity,
      first_sequence: "9223372036854775807",
      last_sequence: "9223372036854775807",
      reason: "acknowledgement_unconfirmed",
    };
    const coverage = {
      source_id: "backend",
      through: "10",
      status: "unknown",
      gaps: [{ position: "10", report }],
      truncated: false,
    };
    expect(sourceCoverage.parse(coverage)).toEqual(coverage);
    expect(
      sourceCoverage.safeParse({ ...coverage, status: "complete" }).success,
    ).toBe(false);
    for (const invalid of [0, "01", "9223372036854775808"]) {
      expect(producerSequence.safeParse(invalid).success).toBe(false);
    }
  });

  it("preserves distinct model requests and rejects oversized context lists", () => {
    const contexts = [
      {
        event_id: "one",
        invocation_id: "836de1cf-662c-45d3-9cad-8f333a04d1a9",
        model: null,
        request: { status: "available", text: "observed A" },
        response: { status: "not_captured" },
        mapping_coverage: "unknown",
        memories: [],
      },
      {
        event_id: "two",
        invocation_id: "836de1cf-662c-45d3-9cad-8f333a04d1aa",
        model: null,
        request: { status: "available", text: "observed B" },
        response: { status: "not_captured" },
        mapping_coverage: "unknown",
        memories: [],
      },
    ];
    const run = {
      source_id: "execution",
      run_id: "run",
      session_id: "session",
      coverage: {
        through: "9007199254740993",
        sources: [
          {
            source_id: "backend",
            status: "unknown",
            gaps: [],
            truncated: false,
          },
          {
            source_id: "execution",
            status: "unknown",
            gaps: [],
            truncated: false,
          },
        ],
      },
      start: null,
      result: null,
      recalls: { searches: [], truncated: false },
      contexts,
      contexts_truncated: false,
      tools: [],
      tools_truncated: false,
    };
    expect(runEvidence.parse(run)).toMatchObject({
      coverage: run.coverage,
      contexts,
    });
    expect(
      runEvidence.safeParse({
        ...run,
        contexts: [
          ...contexts,
          ...contexts,
          ...contexts,
          ...contexts,
          ...contexts,
        ],
      }).success,
    ).toBe(false);
  });
});
