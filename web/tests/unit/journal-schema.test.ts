import { describe, expect, test } from "vitest";
import { version } from "../../src/features/memories/schema";
import { parseHistoryPage } from "../../src/features/memories/version-history";
import { runEvidence } from "../../src/features/runs/schema";
import { parseEventPage } from "../../src/features/timeline/schema";
import { contentSummaries, readContentPart } from "../../src/journal/content";

describe("Journal read contracts", () => {
  test("keeps immutable capture provenance and accepts extra fields", () => {
    const stored = {
      source_id: "local",
      version_id: "earlier",
      native_id: "deployment-region",
      text: "west",
      captured_by: "write",
    };
    expect(version.parse({ ...stored, future_field: 4 })).toEqual(stored);
    expect(version.safeParse({ ...stored, captured_by: null }).success).toBe(
      false,
    );
  });

  test("preserves distinct history versions with identical text", () => {
    const stored = {
      source_id: "local",
      native_id: "record",
      text: "same",
      captured_by: "write",
    };
    const page = parseHistoryPage({
      versions: [
        { ...stored, version_id: "00000000-0000-4000-8000-000000000001" },
        { ...stored, version_id: "00000000-0000-4000-8000-000000000002" },
      ],
      through: "9007199254740993",
      next_cursor: "opaque",
    });
    expect(page.items.map((item) => item.version_id)).toEqual([
      "00000000-0000-4000-8000-000000000001",
      "00000000-0000-4000-8000-000000000002",
    ]);
    expect(page.through).toBe("9007199254740993");
    expect(page.nextCursor).toBe("opaque");
    expect(() => parseHistoryPage({ versions: [], through: "0" })).toThrow();
  });

  test("distinguishes unavailable evidence from invalid evidence", () => {
    const run = {
      source_id: "local",
      run_id: "question-session",
      session_id: "question-session",
      start: null,
      context: null,
      result: null,
      recalls: { searches: [], truncated: false },
    };
    expect(runEvidence.parse(run)).toEqual(run);
    expect(runEvidence.safeParse({ ...run, context: undefined }).success).toBe(
      false,
    );
    expect(runEvidence.safeParse({ ...run, start: undefined }).success).toBe(
      false,
    );
    expect(runEvidence.safeParse({ ...run, recalls: undefined }).success).toBe(
      false,
    );
  });

  test("requires the backend source on a resolved recall", () => {
    const retrieval = {
      source_id: "backend",
      event_id: "recall",
      position: 0,
      version_id: null,
    };
    const run = {
      source_id: "execution",
      run_id: "task",
      session_id: "session",
      start: null,
      context: { event_id: "request", fragment: "observed", retrieval },
      result: null,
      recalls: { searches: [], truncated: false },
    };
    expect(runEvidence.parse(run).context?.retrieval).toEqual(retrieval);
    expect(
      runEvidence.safeParse({
        ...run,
        context: {
          ...run.context,
          retrieval: { ...retrieval, source_id: undefined },
        },
      }).success,
    ).toBe(false);
  });

  test("preserves a continuation and rejects a malformed position", () => {
    expect(
      parseEventPage({
        events: [],
        through: "9007199254740993",
        next_cursor: "opaque",
      }),
    ).toEqual({ items: [], through: "9007199254740993", nextCursor: "opaque" });
    expect(() =>
      parseEventPage({ events: [], through: "-1", next_cursor: null }),
    ).toThrow();
    expect(() =>
      parseEventPage({
        events: [],
        through: "9223372036854775808",
        next_cursor: null,
      }),
    ).toThrow();
  });

  test("rejects a claim that missing parts form a complete capture", () => {
    const summary = {
      field: "model_context",
      status: "available",
      byte_length: "8193",
      chunks: 2,
      received: 1,
    };
    expect(contentSummaries.safeParse([summary]).success).toBe(false);
    expect(contentSummaries.parse([{ ...summary, status: "partial" }])).toEqual(
      [{ ...summary, status: "partial" }],
    );
  });

  test("reads a scoped content part and rejects a different part identity", async () => {
    const { signal } = new AbortController();
    await expect(
      readContentPart(
        {
          event: "captured event",
          source: "scope/backend",
          read: (path, cancellation) => {
            expect(path).toBe(
              "events/scope%2Fbackend/captured%20event/content/model_context/1",
            );
            expect(cancellation).toBe(signal);
            return Promise.resolve({ index: 0, text: "Stale content" });
          },
        },
        "model_context",
        1,
        signal,
      ),
    ).rejects.toThrow("wrong part");
  });
});
