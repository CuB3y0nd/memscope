import { describe, expect, it } from "vitest";
import { checkResult, checkPreview } from "../../../src/journal/evidence/check";
import { findingExperiments } from "../../../src/journal/evidence/experiment";
import { budget } from "../../../src/journal/operations";

const subject = { source_id: "backend", event_id: "event" };
const check = { id: "approved", revision: "2" };

describe("independent checks", () => {
  it("requires identity, method and version on stored results", () => {
    const result = {
      check_id: "published",
      check,
      check_name: "Preserve uncertainty",
      subject,
      method: "independent_review",
      method_version: 1,
      input: null,
      through: "9007199254740993",
      checked_at: "2026-01-03 12:00:00",
      outcome: "violated",
      requirements: [false],
      gaps: [],
    };
    expect(checkResult.parse(result)).toEqual(result);
    expect(
      checkResult.safeParse({ ...result, method_version: 2 }).success,
    ).toBe(false);
    expect(
      checkResult.safeParse({ ...result, check: { id: check.id } }).success,
    ).toBe(false);
  });

  it("preserves repeated occurrences and distinguishes clipped from missing text", () => {
    const occurrence = {
      event: subject,
      role: "New Messages",
      slot: 0,
      bytes: 2,
      text: "[]",
      truncated: false,
    };
    const preview = {
      subject,
      through: "9",
      requests: 1,
      review_bytes: 12,
      gaps: [],
      evidence: [
        occurrence,
        { ...occurrence, slot: 1 },
        { ...occurrence, slot: 2, text: null, truncated: true },
      ],
    };
    expect(checkPreview.parse(preview)).toEqual(preview);
    expect(
      checkPreview.safeParse({ ...preview, review_bytes: -1 }).success,
    ).toBe(false);
  });
});

describe("repair verification", () => {
  const fresh = {
    state: "satisfied",
    behavior: "satisfied",
    regression: "satisfied",
    capture_complete: true,
  };
  function accepted(state: string, recheck?: unknown) {
    return findingExperiments.safeParse({
      truncated: false,
      experiments: [
        {
          reference: {
            id: "9644f537-2a28-4d87-9063-04b1b96ceaf2",
            revision: "1",
          },
          goal: "recovery",
          outcome: "passed",
          control: null,
          treatment: null,
          repair_approval: {
            target_label: "Sandbox",
            expires_at: "1799000000",
            state,
            recheck,
          },
        },
      ],
    }).success;
  }
  it("requires fresh outcomes and complete capture before a positive claim", () => {
    expect(accepted("verified", fresh)).toBe(true);
    expect(accepted("verified")).toBe(false);
    expect(accepted("verified", { ...fresh, capture_complete: false })).toBe(
      false,
    );
    for (const field of ["state", "behavior", "regression"]) {
      const incomplete = { ...fresh, [field]: "inconclusive" };
      expect(accepted("verified", incomplete)).toBe(false);
      expect(accepted("failed", incomplete)).toBe(true);
    }
  });
  it("keeps unconfirmed native outcomes distinct from new checks", () => {
    for (const state of [
      "approved",
      "applying",
      "rejected",
      "partial",
      "unknown",
      "committed",
      "rechecking",
    ]) {
      expect(accepted(state)).toBe(true);
      expect(accepted(state, fresh)).toBe(false);
    }
  });
});

describe("operator budget", () => {
  it("rejects rounding, exponents and spending without a positive limit", () => {
    const saved = {
      revision: "2",
      allow_credits: false,
      credit_limit: "0",
      unpriced_call_limit: 0,
      deadline_seconds: 60,
      analyst: { model: "gpt-6.1-terra", reasoning: "medium" },
      reviewer: { model: "gpt-6.1-terra", reasoning: "medium" },
    };
    expect(budget.parse(saved)).toEqual(saved);
    const approved = { ...saved, allow_credits: true };
    for (const credit_limit of [
      "0",
      "0.000000",
      "-1",
      "0.1234567",
      "001",
      "1e3",
      "10000000000",
    ]) {
      expect(budget.safeParse({ ...approved, credit_limit }).success).toBe(
        false,
      );
    }
    const exact = { ...approved, credit_limit: "9999999999.999999" };
    expect(budget.parse(exact)).toEqual(exact);
    for (const deadline_seconds of [0, 1.5, 901]) {
      expect(budget.safeParse({ ...exact, deadline_seconds }).success).toBe(
        false,
      );
    }
    for (const unpriced_call_limit of [-1, 1.5, 65]) {
      expect(budget.safeParse({ ...exact, unpriced_call_limit }).success).toBe(
        false,
      );
    }
  });
});
