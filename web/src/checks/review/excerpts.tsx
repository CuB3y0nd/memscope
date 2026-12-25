import { Disclosure } from "../../ui/disclosure";
import { useState } from "react";
import { quoteError, type Excerpt, type ReviewField } from "./review";
import { fieldLabel } from "../preview";

/** One recorded field. Text selection always stays inside this occurrence. */
export function Passage({
  field,
  highlight,
  choose,
}: {
  field: ReviewField;
  highlight: string | undefined;
  choose?: (quote: Excerpt | undefined) => void;
}) {
  const [error, setError] = useState<string>();
  const body = field.text ?? "";
  const label = fieldLabel(field.role);
  // Exclude the speaker label from a whole, single user message. The server
  // resolves the selected characters against the original unmodified slot.
  const whole =
    field.role === "New Messages" && !body.trimEnd().includes("\n")
      ? body.replace(/^user: /u, "").trimEnd()
      : body;
  const offset = highlight ? body.indexOf(highlight) : -1;

  function select(value: string) {
    if (!choose || !value) return;
    const text = value.trim();
    const message = quoteError(body, text);
    setError(message);
    choose(message ? undefined : { slot: field.slot, text });
  }

  function selection(node: HTMLElement) {
    const range = window.getSelection();
    if (
      !range ||
      range.isCollapsed ||
      !node.contains(range.anchorNode) ||
      !node.contains(range.focusNode)
    )
      return;
    select(range.toString());
    range.removeAllRanges();
  }

  return (
    <div className="min-w-0 px-3 py-3">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-1">
        <h4 className="text-sm font-semibold">{label}</h4>
        {choose &&
          !quoteError(body, whole) &&
          (field.role === "Stored memory" ||
            (body.startsWith("user: ") && !body.trimEnd().includes("\n"))) &&
          highlight !== whole && (
            <button
              type="button"
              className="text-sm font-medium text-accent hover:underline"
              onClick={() => {
                select(whole);
              }}
            >
              Use full {field.role === "Stored memory" ? "memory" : "input"}
            </button>
          )}
      </div>
      <p
        className="max-h-52 overflow-auto whitespace-pre-wrap wrap-anywhere"
        onMouseUp={(event) => {
          selection(event.currentTarget);
        }}
        onTouchEnd={(event) => {
          selection(event.currentTarget);
        }}
      >
        {highlight && offset !== -1 ? (
          <>
            {body.slice(0, offset)}
            <mark>{highlight}</mark>
            {body.slice(offset + highlight.length)}
          </>
        ) : (
          body
        )}
      </p>
      {choose && (
        <Disclosure
          className="mt-2 text-sm"
          label={highlight ? "Adjust excerpt" : "Paste an exact excerpt"}
        >
          <label className="field mt-2">
            {label} excerpt
            <textarea
              key={highlight}
              rows={2}
              defaultValue={highlight}
              onBlur={(event) => {
                select(event.currentTarget.value);
              }}
            />
          </label>
        </Disclosure>
      )}
      {error && choose && (
        <p role="alert" className="mt-1 text-sm text-danger">
          {error}
        </p>
      )}
    </div>
  );
}
