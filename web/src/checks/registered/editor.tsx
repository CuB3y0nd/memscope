import { SelectField } from "../../ui/select-field";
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
import { CheckDialog } from "../dialog";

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
    <CheckDialog
      title={existing ? "Edit check" : "New check"}
      closeLabel="Close check settings"
      close={close}
      busy={busy}
      centered
    >
      {error || loading || !selected ? (
        <div className="check-form-body">
          {error ? (
            <ReadError error={error} />
          ) : loading ? (
            <Loading>Reading available checks…</Loading>
          ) : (
            <Unknown>
              No supported check is available for this source. Review the
              registered sources in Settings.
            </Unknown>
          )}
        </div>
      ) : (
        <>
          {!existing &&
            (options.length === 1 ? (
              <p className="check-preset-summary">
                <span>Preset</span> {selected.template.name}
              </p>
            ) : (
              <div className="field check-preset-picker">
                <span>Preset</span>
                <SelectField
                  label="Preset"
                  value={selected.template.preset}
                  disabled={busy}
                  onValueChange={(next) => {
                    const option = options.find(
                      ({ template }) => template.preset === next,
                    );
                    if (option) setPreset(option.template.preset);
                  }}
                  options={options.map(({ template }) => ({
                    value: template.preset,
                    label: template.name,
                  }))}
                />
              </div>
            ))}
          <CheckForm
            key={selected.template.preset}
            template={selected.template}
            source={selected.source}
            existing={existing}
            recording={selection?.subject}
            saved={saved}
            disabled={disabled}
            close={close}
            setBusy={setBusy}
          />
        </>
      )}
    </CheckDialog>
  );
}
