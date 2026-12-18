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
  value,
  available,
  update,
}: {
  value: InvestigationSettings;
  available: InvestigationEvidenceKind[];
  update: (settings: InvestigationSettings) => void;
}) {
  return (
    <fieldset className="detail-stack">
      <legend className="mb-2 text-base font-semibold">
        Analyst investigation
      </legend>
      <p className="text-sm text-muted">
        These choices apply after a confirmed issue. They leave the independent
        check unchanged. Running the Analyst requires separate approval and
        budget.
      </p>
      <label className="field">
        Prepare an investigation
        <select
          value={value.trigger}
          onChange={(event) => {
            update({
              ...value,
              trigger:
                event.currentTarget.value === "on_confirmed_violation"
                  ? "on_confirmed_violation"
                  : "manual",
            });
          }}
        >
          <option value="manual">{investigationTriggerLabels.manual}</option>
          <option value="on_confirmed_violation">
            {investigationTriggerLabels.on_confirmed_violation}
          </option>
        </select>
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
      <fieldset className="detail-stack">
        <legend className="mb-2 font-medium">
          Initial evidence for the Analyst
        </legend>
        {available.map((kind) => (
          <label className="flex items-start gap-2" key={kind}>
            <input
              type="checkbox"
              className="mt-1 accent-accent"
              checked={value.initial_evidence.includes(kind)}
              onChange={(event) => {
                const enabled = event.currentTarget.checked;
                update({
                  ...value,
                  initial_evidence: available.filter((item) =>
                    item === kind
                      ? enabled
                      : value.initial_evidence.includes(item),
                  ),
                });
              }}
            />
            <span>
              {investigationEvidenceLabels[kind]}
              <span className="block text-sm text-muted">
                {description[kind]}
              </span>
            </span>
          </label>
        ))}
        {value.initial_evidence.length === 0 && (
          <p className="text-sm text-muted">
            Only the question and finding link will be included initially.
          </p>
        )}
      </fieldset>
    </fieldset>
  );
}
