import { z } from "zod";
import type { CapturedText } from "../journal/evidence/schema";

const questionField = z.object({
  question: z.string().refine((text) => text.trim().length > 0),
});

/**
 * Display the explicitly recorded question or request. Other structured input
 * remains available verbatim without assigning meaning to its fields.
 */
export function describeTaskInput(text: string): {
  label: string;
  request?: string;
  encoded: boolean;
} {
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    return { label: "Request", request: text, encoded: false };
  }
  if (typeof parsed === "string") {
    return { label: "Request", request: parsed, encoded: true };
  }
  if (parsed === null || typeof parsed !== "object") {
    return { label: "Request", request: text, encoded: false };
  }
  const question = questionField.safeParse(parsed);
  return question.success
    ? { label: "Question", request: question.data.question, encoded: true }
    : { label: "Task input", encoded: true };
}

/** A task start preview exposes the question without including the JSON envelope. */
export function taskInputPreview(input: CapturedText): string | undefined {
  if (input.status === "truncated")
    return "Only part of the input was captured.";
  if (input.status !== "available") return undefined;
  return describeTaskInput(input.text).request ?? "Structured input recorded.";
}
