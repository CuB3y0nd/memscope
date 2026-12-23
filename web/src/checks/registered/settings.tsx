import { SelectField } from "../../ui/select-field";
import type { RefObject } from "react";
import { Checkbox } from "../../ui/checkbox";
import { investigationEvidenceLabels } from "../../workbench/findings/investigation-labels";
import type {
  InvestigationEvidenceKind,
  InvestigationSettings,
} from "../../journal/evidence/investigation";

/** When an investigation may be prepared from a Finding. */
export const investigationTriggerLabels: Record<
  InvestigationSettings["trigger"],
  string
> = {
  manual: "When I request it from a finding",
  on_confirmed_violation: "After an independent check confirms an issue",
};

const description: Record<InvestigationEvidenceKind, string> = {
  stored_memory: "The exact version the backend wrote.",
  source_message: "The original message cited in the review.",
  model_use: "The passage sent to the model from this version.",
};

/** Keep the follow-up question and disclosure separate from independent checking. */
export function InvestigationFields({
  panel,
  value,
  available,
  update,
}: {
  panel: RefObject<HTMLElement | null>;
  value: InvestigationSettings;
  available: InvestigationEvidenceKind[];
  update: (settings: InvestigationSettings) => void;
}) {
  return (
    <section
      ref={panel}
      tabIndex={-1}
      className="check-form-analyst"
      aria-label="Analyst investigation"
    >
      <fieldset className="check-evidence-options">
        <legend className="mb-2 text-base font-semibold">
          Initial evidence for the Analyst
        </legend>
        {available.map((kind) => (
          <label key={kind}>
            <Checkbox
              checked={value.initial_evidence.includes(kind)}
              onCheckedChange={(checked) => {
                update({
                  ...value,
                  initial_evidence: available.filter((item) =>
                    item === kind
                      ? checked
                      : value.initial_evidence.includes(item),
                  ),
                });
              }}
            />
            <span>
              {investigationEvidenceLabels[kind]}
              <span className="block text-muted">{description[kind]}</span>
            </span>
          </label>
        ))}
        <p className="mt-2 text-xs text-muted">
          Selected fields accompany the finding and published review when
          available. An investigation of a selected answer also includes the
          question, verified model use, and answer. Dispatch requires approval
          and budget.
        </p>
      </fieldset>
      <label className="field">
        Prepare an investigation
        <SelectField
          label="Prepare an investigation"
          value={value.trigger}
          onValueChange={(next) => {
            update({
              ...value,
              trigger:
                next === "on_confirmed_violation"
                  ? "on_confirmed_violation"
                  : "manual",
            });
          }}
          options={Object.entries(investigationTriggerLabels).map(
            ([value, label]) => ({ value, label }),
          )}
        />
      </label>
      <label className="field">
        Investigation question (optional)
        <textarea
          rows={2}
          maxLength={1024}
          placeholder="Leave blank to investigate a possible repair."
          value={value.question ?? ""}
          onChange={(event) => {
            update({ ...value, question: event.currentTarget.value });
          }}
        />
      </label>
    </section>
  );
}
