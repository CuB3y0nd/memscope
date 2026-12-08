import { describe, expect, test } from "vitest";
import { version } from "../../src/features/memories/schema";
import { runEvidence } from "../../src/features/runs/schema";
import { parseEventPage } from "../../src/features/timeline/schema";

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
});
