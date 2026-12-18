import { useState, type SubmitEvent } from "react";
import type {
  ApprovedReference,
  CheckPreparation,
  ReferenceApproval,
} from "../../journal/evidence/check";

const sourceLabels = {
  Attestation: "Independent statement",
  ExistingContent: "Approved independent material",
  Excerpt: "External source",
  Benchmark: "Benchmark reference",
} as const;

/** Display the approved reference as ordered plain text and identifiable provenance. */
export function ReferenceSummary({
  reference,
}: {
  reference: ApprovedReference;
}) {
  const source = reference.source;
  return (
    <div className="detail-stack">
      {reference.texts.length ? (
        <ol className="reference-list">
          {reference.texts.map((text, index) => (
            <li key={index} className="whitespace-pre-wrap wrap-anywhere">
              {text}
            </li>
          ))}
        </ol>
      ) : (
        <p>No reference facts</p>
      )}
      <p className="text-muted">
        {sourceLabels[source.kind]}
        {source.kind === "Excerpt" && <> · {source.origin}</>}
        {source.kind === "Attestation" && source.note && <> · {source.note}</>}
      </p>
    </div>
  );
}

/** Collect an explicit source and one unchanged string per reference field. */
export function ReferenceForm({
  preparation,
  busy,
  onDirty,
  onSubmit,
}: {
  preparation: CheckPreparation;
  busy: boolean;
  onDirty: () => void;
  onSubmit: (reference: ReferenceApproval) => void;
}) {
  const [texts, setTexts] = useState([""]);
  const [kind, setKind] = useState<
    "Attestation" | "Excerpt" | "ExistingContent" | "Reuse"
  >(preparation.attestation_allowed ? "Attestation" : "Excerpt");
  const [source, setSource] = useState("");
  const [excerpt, setExcerpt] = useState("");
  const [sameExcerpt, setSameExcerpt] = useState(true);
  const [dataId, setDataId] = useState("");
  const [slot, setSlot] = useState(0);
  const [empty, setEmpty] = useState(false);
  const existing = preparation.reusable.find(
    (reference) => reference.data.id === dataId,
  );
  const usesExisting = kind === "Reuse" || kind === "ExistingContent";
  const needsText = kind !== "Reuse" && !empty;
  const validSource =
    kind === "Excerpt"
      ? Boolean(
          source.trim() &&
          ((sameExcerpt && texts.length === 1 && !empty) || excerpt.trim()),
        )
      : !usesExisting ||
        (existing !== undefined &&
          (kind === "Reuse" || existing.texts[slot] !== undefined));
  const canSubmit =
    validSource &&
    (!needsText || texts.every((text) => text.trim().length > 0));

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !canSubmit) return;
    if (kind === "Reuse" && existing) {
      onSubmit({ kind, data: existing.data });
    } else if (kind === "ExistingContent" && existing) {
      onSubmit({
        kind: "New",
        texts: empty ? [] : texts,
        source: { kind, owner: existing.data, slot },
      });
    } else if (kind === "Attestation") {
      onSubmit({
        kind: "New",
        texts: empty ? [] : texts,
        source: { kind, note: source.trim() ? source : null },
      });
    } else if (kind === "Excerpt") {
      onSubmit({
        kind: "New",
        texts: empty ? [] : texts,
        source: {
          kind,
          origin: source,
          excerpt:
            sameExcerpt && texts.length === 1 && !empty
              ? (texts[0] ?? "")
              : excerpt,
        },
      });
    }
  }

  return (
    <form className="detail-stack" onChange={onDirty} onSubmit={submit}>
      <label className="field">
        <span>Source</span>
        <select
          value={kind}
          disabled={busy}
          onChange={(event) => {
            const choice = event.target.value;
            if (
              choice === "Attestation" ||
              choice === "Excerpt" ||
              choice === "ExistingContent" ||
              choice === "Reuse"
            ) {
              setKind(choice);
              setSource("");
            }
          }}
        >
          {preparation.attestation_allowed && (
            <option value="Attestation">My independent statement</option>
          )}
          <option value="Excerpt">External source excerpt</option>
          {preparation.reusable.length > 0 && (
            <>
              <option value="ExistingContent">An approved source text</option>
              <option value="Reuse">Reuse an approved reference</option>
            </>
          )}
        </select>
      </label>
      {usesExisting && (
        <label className="field">
          <span>Approved reference</span>
          <select
            value={dataId}
            disabled={busy}
            onChange={(event) => {
              setDataId(event.target.value);
              setSlot(0);
            }}
          >
            <option value="">Select a reference</option>
            {preparation.reusable.map((reference) => (
              <option key={reference.data.id} value={reference.data.id}>
                {reference.texts[0]?.slice(0, 100) ?? "No reference facts"}
              </option>
            ))}
          </select>
        </label>
      )}
      {kind === "Reuse" && existing && (
        <ReferenceSummary reference={existing} />
      )}
      {kind === "ExistingContent" && existing && (
        <label className="field">
          <span>Source text</span>
          <select
            value={slot}
            disabled={busy}
            onChange={(event) => {
              setSlot(Number(event.target.value));
            }}
          >
            {existing.texts.map((text, index) => (
              <option key={index} value={index}>
                {text.slice(0, 100)}
              </option>
            ))}
          </select>
        </label>
      )}
      {needsText && (
        <>
          {texts.map((text, index) => (
            <label key={index} className="field">
              <span>
                {texts.length === 1
                  ? "Reference"
                  : `Reference ${String(index + 1)}`}
              </span>
              <textarea
                className="rounded border border-rule p-2"
                rows={3}
                value={text}
                disabled={busy}
                onChange={(event) => {
                  const value = event.target.value;
                  setTexts((items) =>
                    items.map((item, position) =>
                      position === index ? value : item,
                    ),
                  );
                }}
              />
            </label>
          ))}
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              className="button quiet"
              disabled={busy || texts.length >= 64}
              onClick={() => {
                onDirty();
                setTexts((items) => [...items, ""]);
              }}
            >
              Add another reference
            </button>
            {texts.length > 1 && (
              <button
                type="button"
                className="button quiet"
                disabled={busy}
                onClick={() => {
                  setTexts((items) => items.slice(0, -1));
                }}
              >
                Remove last reference
              </button>
            )}
          </div>
        </>
      )}
      {kind !== "Reuse" && preparation.empty_reference_allowed && (
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={empty}
            disabled={busy}
            onChange={(event) => {
              setEmpty(event.target.checked);
            }}
          />
          No reference facts
        </label>
      )}
      {kind === "Attestation" && (
        <label className="field">
          <span>Source note (optional)</span>
          <input
            value={source}
            disabled={busy}
            onChange={(event) => {
              setSource(event.target.value);
            }}
          />
        </label>
      )}
      {kind === "Excerpt" && (
        <>
          <label className="field">
            <span>Source location or edition</span>
            <input
              value={source}
              disabled={busy}
              onChange={(event) => {
                setSource(event.target.value);
              }}
            />
          </label>
          {texts.length === 1 && !empty && (
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={sameExcerpt}
                disabled={busy}
                onChange={(event) => {
                  setSameExcerpt(event.target.checked);
                }}
              />
              Reference is the original excerpt
            </label>
          )}
          {(texts.length !== 1 || empty || !sameExcerpt) && (
            <label className="field">
              <span>Original excerpt</span>
              <textarea
                className="rounded border border-rule p-2"
                rows={3}
                value={excerpt}
                disabled={busy}
                onChange={(event) => {
                  setExcerpt(event.target.value);
                }}
              />
            </label>
          )}
        </>
      )}
      <p className="text-muted">
        Approve this reference for the displayed check, observation and its
        actual time.
      </p>
      <button
        type="submit"
        className="button primary self-start"
        disabled={busy || !canSubmit}
      >
        {preparation.current
          ? "Approve replacement & run"
          : "Approve reference & run"}
      </button>
    </form>
  );
}
