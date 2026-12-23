import * as RadioGroup from "@radix-ui/react-radio-group";
import { Radio } from "../../ui/radio";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { readJournal } from "../../journal/client";
import {
  checkSources,
  checkTemplates,
  type CheckApproval,
  type EventRef,
} from "../../journal/evidence/check";
import { useSettings } from "../../journal/use-settings";
import { Loading, ReadError, Unknown } from "../../ui/status";
import { sourceName } from "./profiles";
import { CheckSheet } from "../sheet";

import { CheckForm, type SavedCheck, type OnApproval } from "./form";
type Selection = { kind: CheckApproval["subject_kind"]; subject: EventRef };
/** Edit an approved question or start from a qualified preset and optional recording. */
export function RegisteredCheckEditor({
  existing,
  selection,
  close,
  saved,
  disabled,
}: {
  existing?: SavedCheck;
  selection?: Selection;
  close: () => void;
  saved: OnApproval;
  disabled?: () => void;
}) {
  const [preset, setPreset] = useState(existing?.definition.preset);
  const [busy, setBusy] = useState(false);
  const { capabilities, deployment } = useSettings();
  const templates = useQuery({
    queryKey: ["check-templates"],
    queryFn: ({ signal }) =>
      readJournal("checks/templates", checkTemplates, signal),
  });
  const sources = useQuery({
    queryKey: ["check-sources"],
    queryFn: ({ signal }) =>
      readJournal("checks/sources", checkSources, signal),
  });
  const capture = deployment?.capture_sources;
  const currentSource =
    existing?.binding.source_id ?? selection?.subject.source_id;
  const options =
    templates.isSuccess && sources.isSuccess && capture
      ? templates.data.flatMap((template) => {
          if (selection && template.subject_kind !== selection.kind) return [];
          if (existing && template.preset !== existing.definition.preset)
            return [];
          const source =
            currentSource ??
            (template.source_kind === "backend"
              ? capture.backend_source_id
              : capture.execution_source_id);
          if (
            !sources.data.some(
              ({ id, kind }) => id === source && kind === template.source_kind,
            )
          )
            return [];
          if (
            template.preset === "source_fidelity" &&
            source === capture.backend_source_id &&
            !(
              capture.backend_profile?.observations.includes("extract") &&
              capture.backend_profile.observations.includes("write")
            )
          )
            return [];
          return [{ template, source }];
        })
      : [];
  const selected = preset
    ? options.find(({ template }) => template.preset === preset)
    : options[0];
  const error = templates.error ?? sources.error ?? capabilities.error;
  const loading =
    templates.isPending || sources.isPending || capabilities.isPending;

  return (
    <CheckSheet
      title={existing ? "Edit check" : "New check"}
      closeLabel="Close check settings"
      close={close}
      busy={busy}
    >
      <div className="detail-stack p-5">
        {error ? (
          <ReadError error={error} />
        ) : loading ? (
          <Loading>Reading available checks…</Loading>
        ) : (
          options.length === 0 && (
            <Unknown>
              No supported check is available for this source. Review the
              registered sources in Settings.
            </Unknown>
          )
        )}
        {!existing && options.length > 0 && (
          <fieldset disabled={busy}>
            <legend className="mb-2 font-semibold">Start from a preset</legend>
            <RadioGroup.Root
              aria-label="Start from a preset"
              className="grid gap-2 sm:grid-cols-2"
              value={selected?.template.preset ?? ""}
              disabled={busy}
              onValueChange={(next) => {
                const option = options.find(
                  ({ template }) => template.preset === next,
                );
                if (option) setPreset(option.template.preset);
              }}
            >
              {options.map(({ template }) => (
                <label key={template.preset} className="choice-row">
                  <Radio value={template.preset} />
                  <span>
                    <span className="font-medium">{template.name}</span>
                    <span className="block text-sm text-muted">
                      {sourceName(template.subject_kind)}
                    </span>
                  </span>
                </label>
              ))}
            </RadioGroup.Root>
          </fieldset>
        )}
        {selected && !error && (
          <CheckForm
            key={selected.template.preset}
            template={selected.template}
            source={selected.source}
            existing={existing}
            recording={selection?.subject}
            saved={saved}
            disabled={disabled}
            setBusy={setBusy}
          />
        )}
      </div>
    </CheckSheet>
  );
}
