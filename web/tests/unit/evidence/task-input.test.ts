import { describe, expect, it } from "vitest";
import {
  describeTaskInput,
  taskInputPreview,
} from "../../../src/evidence/task-input";

describe("task input presentation", () => {
  it("uses the recorded question and withholds the surrounding fields from the preview", () => {
    const text = JSON.stringify({
      question: "Which office is current?\nInclude the region.",
      request_id: "internal-request",
    });
    expect(describeTaskInput(text)).toEqual({
      label: "Question",
      request: "Which office is current?\nInclude the region.",
      encoded: true,
    });
    expect(taskInputPreview({ status: "available", text })).toBe(
      "Which office is current?\nInclude the region.",
    );
  });

  it("preserves a plain or JSON-encoded request", () => {
    expect(describeTaskInput("Move the meeting.")).toEqual({
      label: "Request",
      request: "Move the meeting.",
      encoded: false,
    });
    expect(describeTaskInput('"Move the meeting."')).toEqual({
      label: "Request",
      request: "Move the meeting.",
      encoded: true,
    });
  });

  it("does not guess a question from other structured input or missing evidence", () => {
    for (const text of ['{"question":" ","topic":"office"}', '["office"]']) {
      expect(taskInputPreview({ status: "available", text })).toBe(
        "Structured input recorded.",
      );
    }
    expect(
      taskInputPreview({ status: "truncated", text: '{"question":' }),
    ).toBe("Only part of the input was captured.");
    expect(taskInputPreview({ status: "not_captured" })).toBeUndefined();
    expect(taskInputPreview({ status: "unavailable" })).toBeUndefined();
  });
});
