import { useQueryClient } from "@tanstack/react-query";
import { Link, useBlocker, useNavigate } from "@tanstack/react-router";
import { useRef, useState } from "react";
import { JournalError, readJournal } from "../../journal/client";
import { ruleReference, type CheckRule } from "../../journal/evidence/check";
import {
  draftReference,
  ruleDraft,
  sourceAnalysis,
  type BindingSource,
  type ManagedRule,
  type RuleDraft,
  type SaveRuleDraft,
} from "../../journal/specifications";
import { useEditorRequest } from "./actions";
import {
  BindingForm,
  bindingSelection,
  initialBinding,
  type BindingFields,
} from "./binding";
import { BindingReview } from "./review";
import { SourceField } from "./source-field";
import { maxSourceBytes, sourceDigest } from "./source";

const starterRule = `rule task_completed {
    on TaskResult as event;
    require event.payload.outcome == TaskOutcome.Completed;
}
`;

/** Edit the buffer, freeze a proposal, and explicitly activate the reviewed binding. */
export function RuleEditor({
  draft: initial,
  prior,
  sources,
}: {
  draft: RuleDraft | undefined;
  prior: { rule: CheckRule["rule"]; document: ManagedRule } | undefined;
  sources: BindingSource[];
}) {
  const navigate = useNavigate({ from: "/rules/edit" });
  const client = useQueryClient();
  const request = useEditorRequest();
  const [title, setTitle] = useState(
    initial?.title ??
      prior?.document.binding.declaration ??
      "Untitled specification",
  );
  const [source, setSource] = useState(
    initial?.source ?? prior?.document.source ?? starterRule,
  );
  const [version, setVersion] = useState(0);
  const [analysis, setAnalysis] = useState(
    initial?.analysis ?? prior?.document.analysis,
  );
  const [fields, setFields] = useState(
    initial?.binding ?? prior?.document.binding ?? initialBinding,
  );
  const [draft, setDraft] = useState(initial);
  const [review, setReview] = useState(initial?.binding ? initial : undefined);
  const [message, setMessage] = useState<string>();
  const dirty = useRef(false);
  const retry = useRef<{ body: SaveRuleDraft; key: string }>(null);
  const importing = useRef<File | null>(null);
  const { rule, source: scope } = bindingSelection(fields, analysis, sources);
  const canReview =
    Boolean(
      rule && scope && fields.basis.trim().length && title.trim().length,
    ) &&
    (fields.mode === "selected" || rule?.continuous === true) &&
    (rule?.requires_fact_supply !== true || fields.fact_supply_verified);
  const readOnly =
    request.pending !== undefined &&
    request.pending !== "check" &&
    request.pending !== "format";

  useBlocker({
    shouldBlockFn: () =>
      dirty.current && !window.confirm("Discard the unsaved rule changes?"),
    enableBeforeUnload: () => dirty.current,
  });

  function edited() {
    dirty.current = true;
    setReview(undefined);
    setMessage(undefined);
  }

  function changeSource(text: string) {
    if (text === source) return;
    request.cancel();
    edited();
    setVersion((current) => current + 1);
    setSource(text);
    setAnalysis(undefined);
  }

  async function importSource(file: File) {
    importing.current = file;
    if (!file.name.endsWith(".mspec") || file.size > maxSourceBytes) {
      request.setError("Select a .mspec file of up to 256 KiB.");
      return;
    }
    try {
      const text = new TextDecoder("utf-8", {
        fatal: true,
        ignoreBOM: true,
      }).decode(await file.arrayBuffer());
      if (importing.current !== file) return;
      setTitle(file.name.slice(0, -6));
      edited();
      changeSource(text);
      request.setError(undefined);
    } catch {
      request.setError("The selected file must contain valid UTF-8.");
    }
  }

  function checkSource(action: "check" | "format") {
    if (new TextEncoder().encode(source).byteLength > maxSourceBytes) {
      request.setError("The source is larger than 256 KiB.");
      return;
    }
    setMessage(undefined);
    void request.run(
      action,
      async (signal, csrf) => {
        const [result, digest] = await Promise.all([
          readJournal(
            `specifications/${action}`,
            sourceAnalysis,
            signal,
            { version, source },
            csrf,
          ),
          sourceDigest(source),
        ]);
        if (result.version !== version || result.digest !== digest)
          throw new JournalError(409);
        return result;
      },
      (result) => {
        if (result.formatted !== null && result.formatted !== source) {
          changeSource(result.formatted);
          setMessage("Formatted the editor buffer.");
          return;
        }
        if (action === "check" || result.diagnostic) setAnalysis(result);
        if (!result.diagnostic)
          setMessage(
            action === "check"
              ? "Source checked."
              : "Source is already formatted.",
          );
      },
    );
  }

  function save(withBinding: boolean) {
    const binding =
      withBinding && rule && scope
        ? {
            ...fields,
            declaration: rule.name,
            source_id: scope.id,
            attestation_allowed: Boolean(
              rule.parameter && fields.attestation_allowed,
            ),
            empty_reference_allowed: Boolean(
              rule.parameter && fields.empty_reference_allowed,
            ),
            fact_supply_verified:
              rule.requires_fact_supply && fields.fact_supply_verified,
          }
        : null;
    const snapshot = {
      expected: draft?.draft ?? null,
      replaces: initial?.replaces ?? prior?.rule ?? null,
      title,
      source,
      binding,
    };
    const key = JSON.stringify(snapshot);
    const body =
      retry.current?.key === key
        ? retry.current.body
        : { ...snapshot, request_id: crypto.randomUUID() };
    retry.current = { body, key };
    void request.run(
      withBinding ? "review" : "save",
      (signal, csrf) =>
        readJournal("specifications/drafts", ruleDraft, signal, body, csrf),
      (saved) => {
        setDraft(saved);
        setAnalysis(saved.analysis);
        setReview(saved.binding ? saved : undefined);
        if (saved.binding) setFields(saved.binding);
        dirty.current = false;
        retry.current = null;
        setMessage(
          saved.binding ? "Proposal saved for review." : "Source draft saved.",
        );
        client.setQueryData(["rule-draft", saved.draft.id], saved);
        void client.invalidateQueries({ queryKey: ["rule-management"] });
        if (!draft) {
          void navigate({
            to: "/rules/edit",
            search: { draft: saved.draft.id },
            replace: true,
          });
        }
      },
    );
  }

  function approve() {
    if (!review?.binding_digest) return;
    const approval = {
      draft: review.draft,
      replaces: review.replaces,
      source_digest: review.analysis.digest,
      binding_digest: review.binding_digest,
    };
    void request.run(
      "approve",
      (signal, csrf) =>
        readJournal(
          "specifications/approve",
          ruleReference,
          signal,
          approval,
          csrf,
        ),
      (rule) => {
        dirty.current = false;
        void client.invalidateQueries({ queryKey: ["check-rules"] });
        void client.invalidateQueries({ queryKey: ["rule-management"] });
        void navigate({ to: "/rules", search: { rule }, replace: true });
      },
    );
  }

  function revoke() {
    if (
      !prior ||
      !window.confirm("Revoke this approval and stop admitting new checks?")
    )
      return;
    void request.run(
      "revoke",
      (signal, csrf) =>
        readJournal(
          "checks/approvals/revoke",
          ruleReference,
          signal,
          prior.rule,
          csrf,
        ),
      () => {
        dirty.current = false;
        void client.invalidateQueries({ queryKey: ["check-rules"] });
        void navigate({ to: "/rules", search: {}, replace: true });
      },
    );
  }

  function discard() {
    if (!draft || !window.confirm("Discard this saved draft?")) return;
    void request.run(
      "discard",
      (signal, csrf) =>
        readJournal(
          "specifications/drafts/discard",
          draftReference,
          signal,
          draft.draft,
          csrf,
        ),
      () => {
        dirty.current = false;
        void client.invalidateQueries({ queryKey: ["rule-management"] });
        void navigate({ to: "/rules", search: {}, replace: true });
      },
    );
  }

  if (draft?.approval) {
    return (
      <Link
        className="evidence-link mt-4"
        to="/rules"
        search={{ rule: draft.approval }}
      >
        Open approved rule
      </Link>
    );
  }
  return (
    <div className="rule-edit-layout">
      <section className="surface section-body detail-stack">
        <div className="field">
          <label htmlFor="specification-title">Specification name</label>
          <input
            id="specification-title"
            value={title}
            maxLength={120}
            readOnly={readOnly}
            onChange={(event) => {
              edited();
              setTitle(event.currentTarget.value);
            }}
          />
        </div>
        <SourceField
          value={source}
          onChange={changeSource}
          disabled={readOnly}
          diagnostic={analysis?.diagnostic ?? null}
        />
        <div className="flex flex-wrap items-center gap-2">
          <label className="button quiet cursor-pointer">
            Import .mspec
            <input
              type="file"
              accept=".mspec"
              aria-label="Import .mspec"
              className="sr-only"
              disabled={readOnly}
              onChange={(event) => {
                const file = event.currentTarget.files?.[0];
                if (file) void importSource(file);
                event.currentTarget.value = "";
              }}
            />
          </label>
          <button
            type="button"
            className="button"
            disabled={request.pending !== undefined}
            onClick={() => {
              checkSource("format");
            }}
          >
            Format
          </button>
          <button
            type="button"
            className="button"
            disabled={request.pending !== undefined}
            onClick={() => {
              checkSource("check");
            }}
          >
            Check source
          </button>
          <button
            type="button"
            className="button"
            disabled={!title.trim() || request.pending !== undefined}
            onClick={() => {
              save(false);
            }}
          >
            Save source draft
          </button>
          {draft && (
            <button
              type="button"
              className="button quiet"
              onClick={discard}
              disabled={request.pending !== undefined}
            >
              Discard draft
            </button>
          )}
        </div>
        {message && (
          <p role="status" className="text-muted">
            {message}
          </p>
        )}
        {request.error && (
          <p role="alert" className="notice error">
            {request.error}
          </p>
        )}
      </section>
      <section className="surface section-body detail-stack">
        <BindingForm
          fields={fields}
          analysis={analysis}
          sources={sources}
          disabled={readOnly}
          onChange={(next: BindingFields) => {
            edited();
            setFields(next);
          }}
        />
        <button
          type="button"
          className="button primary self-start"
          disabled={!canReview || request.pending !== undefined}
          onClick={() => {
            save(true);
          }}
        >
          Review binding
        </button>
        {prior && initial === undefined && (
          <details className="content-field">
            <summary>Stop this rule</summary>
            <p>
              Revoke the active approval. Its recorded checks remain available.
            </p>
            <button
              type="button"
              className="button"
              disabled={request.pending !== undefined}
              onClick={revoke}
            >
              Revoke binding
            </button>
          </details>
        )}
      </section>
      {review && (
        <BindingReview
          draft={review}
          previous={prior?.document}
          sources={sources}
          busy={request.pending !== undefined}
          approve={approve}
        />
      )}
    </div>
  );
}
