import type {
  BindingSource,
  ProposedBinding,
  SourceAnalysis,
} from "../../journal/specifications";
import { ruleLabel } from "../approval";

/** Authored binding settings. Source and evaluation policy are reviewed in Core. */
export type BindingFields = ProposedBinding;

/** Initial settings for a rule with no approved binding. */
export const initialBinding: BindingFields = {
  declaration: "",
  source_id: "",
  basis: "",
  mode: "selected",
  attestation_allowed: false,
  empty_reference_allowed: false,
  fact_supply_verified: false,
};

/** Display an actual registered role, disambiguating sources only when needed. */
export function sourceLabel(
  source: BindingSource,
  choices: BindingSource[],
): string {
  const role = source.kind === "backend" ? "Memory backend" : "Agent execution";
  return choices.filter(({ kind }) => kind === source.kind).length > 1
    ? `${role} (${source.id})`
    : role;
}

/** Select the compiled declaration and the registered source appropriate for it. */
export function bindingSelection(
  fields: BindingFields,
  analysis: SourceAnalysis | undefined,
  sources: BindingSource[],
) {
  const rules = analysis?.declarations ?? [];
  const available = rules.filter((rule) => rule.available);
  const rule =
    available.find(({ name }) => name === fields.declaration) ??
    (available.length === 1 ? available[0] : undefined);
  const choices = sources.filter(({ kind }) => kind === rule?.source_kind);
  const source =
    choices.find(({ id }) => id === fields.source_id) ??
    (choices.length === 1 ? choices[0] : undefined);
  return { rule, rules, choices, source };
}

/** Edit the known business obligation and bounded settings of one rule binding. */
export function BindingForm({
  fields,
  analysis,
  sources,
  onChange,
  disabled,
}: {
  fields: BindingFields;
  analysis: SourceAnalysis | undefined;
  sources: BindingSource[];
  onChange: (fields: BindingFields) => void;
  disabled: boolean;
}) {
  const { rule, rules, choices, source } = bindingSelection(
    fields,
    analysis,
    sources,
  );
  return (
    <fieldset className="detail-stack" disabled={disabled}>
      <legend className="text-base font-semibold">Binding</legend>
      <div className="field">
        <label htmlFor="binding-declaration">Rule declaration</label>
        <select
          id="binding-declaration"
          value={rule?.name ?? ""}
          onChange={(event) => {
            onChange({
              ...fields,
              declaration: event.currentTarget.value,
              source_id: "",
            });
          }}
        >
          <option value="">Choose a checked declaration</option>
          {rules.map((item) => (
            <option
              key={item.name}
              value={item.name}
              disabled={!item.available}
            >
              {ruleLabel(item.name)} · {item.subject}
              {item.available ? "" : " · Unavailable"}
            </option>
          ))}
        </select>
        {!analysis && (
          <p className="text-sm text-muted">
            Check the source to load its declarations.
          </p>
        )}
      </div>
      <div className="field">
        <label htmlFor="binding-source">Applies to</label>
        <select
          id="binding-source"
          value={source?.id ?? ""}
          onChange={(event) => {
            onChange({ ...fields, source_id: event.currentTarget.value });
          }}
        >
          <option value="">Choose a registered source</option>
          {choices.map((item) => (
            <option key={item.id} value={item.id}>
              {sourceLabel(item, choices)}
            </option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor="binding-basis">Approval basis</label>
        <textarea
          id="binding-basis"
          rows={2}
          maxLength={1024}
          value={fields.basis}
          placeholder="Why should this rule apply to these recordings?"
          onChange={(event) => {
            onChange({ ...fields, basis: event.currentTarget.value });
          }}
        />
      </div>
      <fieldset className="evaluation-mode">
        <legend>Evaluation mode</legend>
        <label>
          <input
            type="radio"
            name="evaluation-mode"
            checked={fields.mode === "selected"}
            onChange={() => {
              onChange({ ...fields, mode: "selected" });
            }}
          />
          <span>
            <strong>Selected</strong>
            <small>Check recordings you choose.</small>
          </span>
        </label>
        <label>
          <input
            type="radio"
            name="evaluation-mode"
            checked={fields.mode === "continuous"}
            disabled={rule?.continuous !== true}
            onChange={() => {
              onChange({ ...fields, mode: "continuous" });
            }}
          />
          <span>
            <strong>Continuous</strong>
            <small>
              {rule?.continuous
                ? "Check matching new recordings after approval."
                : "Available for deterministic rules without independent inputs."}
            </small>
          </span>
        </label>
      </fieldset>
      {rule?.parameter && (
        <fieldset className="binding-reference">
          <legend>Reference policy</legend>
          <label>
            <input
              type="checkbox"
              checked={fields.attestation_allowed}
              onChange={(event) => {
                onChange({
                  ...fields,
                  attestation_allowed: event.currentTarget.checked,
                });
              }}
            />
            Allow an independently approved personal statement
          </label>
          <label>
            <input
              type="checkbox"
              checked={fields.empty_reference_allowed}
              onChange={(event) => {
                onChange({
                  ...fields,
                  empty_reference_allowed: event.currentTarget.checked,
                });
              }}
            />
            Allow explicit approval that no reference facts apply
          </label>
        </fieldset>
      )}
      {rule?.requires_fact_supply && (
        <label className="flex items-start gap-2">
          <input
            type="checkbox"
            className="mt-1"
            checked={fields.fact_supply_verified}
            onChange={(event) => {
              onChange({
                ...fields,
                fact_supply_verified: event.currentTarget.checked,
              });
            }}
          />
          The checked scope requires the facts in the approved reference.
        </label>
      )}
    </fieldset>
  );
}
