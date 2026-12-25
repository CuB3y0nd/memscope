import { DetailDialog } from "../../ui/detail-dialog";
import type { CapturedText } from "../../journal/evidence/schema";
import { Unknown } from "../../ui/status";
import { describeTaskInput } from "../task-input";
import { CapturedValue } from "./content";

/** Show what was asked and keep the original authorized input available on demand. */
export function TaskInput({ value }: { value: CapturedText }) {
  if (value.status === "not_captured" || value.status === "unavailable") {
    return (
      <div>
        <h4>Task input</h4>
        <CapturedValue value={value} />
      </div>
    );
  }
  const summary =
    value.status === "available" ? describeTaskInput(value.text) : undefined;
  return (
    <div>
      <h4>{summary?.label ?? "Task input"}</h4>
      {summary === undefined ? (
        <Unknown>Only part of the input was captured.</Unknown>
      ) : summary.request === undefined ? (
        <p className="text-muted">Structured input recorded.</p>
      ) : (
        <p className="max-w-[72ch] text-base leading-relaxed whitespace-pre-wrap wrap-anywhere">
          {summary.request || "Empty."}
        </p>
      )}
      {(!summary || summary.encoded) && (
        <DetailDialog title="Recorded Task Input" action="View recorded input">
          <CapturedValue value={value} />
        </DetailDialog>
      )}
    </div>
  );
}
