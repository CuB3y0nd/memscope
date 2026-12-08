import type { CapturedText } from "../journal/schema";

/** Show a text input and any limit on what was captured. */
export function TaskInput({
  input,
  preview = false,
}: {
  input: CapturedText;
  preview?: boolean;
}) {
  switch (input.status) {
    case "not_captured":
      return <p className="text-muted">Task input was omitted.</p>;
    case "unavailable":
      return <p className="text-muted">Task input was unavailable.</p>;
    case "available":
    case "truncated":
      return (
        <>
          <p className={`memory-text ${preview ? "line-clamp-2" : ""}`}>
            {input.text || "Empty task input."}
          </p>
          {input.status === "truncated" && <small>Partial task input</small>}
        </>
      );
  }
}
