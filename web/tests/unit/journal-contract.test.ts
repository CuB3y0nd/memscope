import { afterEach, describe, expect, it, vi } from "vitest";
import { readContentPart, contentSummaries } from "../../src/journal/content";
import { sourceCoverage } from "../../src/journal/coverage";
import { journalPosition, producerSequence } from "../../src/journal/schema";
import { runEvidence } from "../../src/journal/run";

afterEach(() => {
  vi.unstubAllGlobals();
});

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
        fragment: "observed A",
        retrieval: null,
      },
      {
        event_id: "two",
        invocation_id: "836de1cf-662c-45d3-9cad-8f333a04d1aa",
        fragment: "observed B",
        retrieval: null,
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
            status: "partial",
            gaps: [],
            truncated: true,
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

  it("distinguishes partial attachment summaries from inconsistent complete claims", () => {
    const summary = {
      field: "model_context",
      status: "partial",
      byte_length: "29",
      chunks: 2,
      received: 1,
    };
    expect(contentSummaries.parse([summary])).toEqual([summary]);
    expect(
      contentSummaries.safeParse([{ ...summary, status: "available" }]).success,
    ).toBe(false);
    expect(contentSummaries.safeParse([summary, summary]).success).toBe(false);
  });

  it("reconstructs original UTF-8 text and uses the owning field path", async () => {
    const text = "exact <memory> ✅ \n";
    const fetcher = vi
      .fn<typeof fetch>()
      .mockResolvedValue(new Response(JSON.stringify({ index: 1, text })));
    vi.stubGlobal("fetch", fetcher);
    const signal = new AbortController().signal;
    await expect(
      readContentPart("source", "event", "model_context", 1, signal),
    ).resolves.toBe(text);
    expect(fetcher).toHaveBeenCalledWith(
      "/v1/events/source/event/content/model_context/1",
      { credentials: "same-origin", cache: "no-store", signal },
    );
  });

  it("rejects a chunk receipt for the wrong index", async () => {
    const fetcher = vi
      .fn<typeof fetch>()
      .mockResolvedValue(
        new Response(JSON.stringify({ index: 0, text: "wrong part" })),
      );
    vi.stubGlobal("fetch", fetcher);
    await expect(
      readContentPart(
        "source",
        "event",
        "model_context",
        1,
        new AbortController().signal,
      ),
    ).rejects.toThrow("wrong part");
  });
});
