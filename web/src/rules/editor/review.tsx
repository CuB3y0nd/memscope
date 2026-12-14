import { useEffect, useRef } from "react";
import type {
  BindingSource,
  ManagedRule,
  RuleDraft,
} from "../../journal/specifications";
import { ruleLabel } from "../approval";
import { sourceLabel } from "./binding";

/** Review the frozen choices and any change from the active approval before acting. */
export function BindingReview({
  draft,
  previous,
  sources,
  busy,
  approve,
}: {
  draft: RuleDraft;
  previous: ManagedRule | undefined;
  sources: BindingSource[];
  busy: boolean;
  approve: () => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus();
  }, []);
  const binding = draft.binding;
  if (!binding) return null;
  const scope = sources.find(({ id }) => id === binding.source_id);
  const priorScope = sources.find(
    ({ id }) => id === previous?.binding.source_id,
  );
  const mode = binding.mode === "continuous" ? "Continuous" : "Selected";
  const priorMode =
    previous?.binding.mode === "continuous" ? "Continuous" : "Selected";
  const reference = draft.analysis.declarations.find(
    ({ name }) => name === binding.declaration,
  )?.parameter;
  return (
    <section
      className="surface rule-review section-body detail-stack"
      aria-labelledby="review-title"
    >
      <h2 id="review-title" ref={heading} tabIndex={-1}>
        Review approval
      </h2>
      <dl className="rule-binding">
        <div>
          <dt>Rule</dt>
          <dd>{ruleLabel(binding.declaration)}</dd>
        </div>
        <div>
          <dt>Applies to</dt>
          <dd>{scope ? sourceLabel(scope, sources) : binding.source_id}</dd>
        </div>
        <div>
          <dt>Mode</dt>
          <dd>
            {previous && priorMode !== mode ? (
              <>
                {priorMode} → {mode}
              </>
            ) : (
              mode
            )}
          </dd>
        </div>
        <div>
          <dt>Basis</dt>
          <dd>{binding.basis}</dd>
        </div>
        {reference && (
          <div>
            <dt>Reference</dt>
            <dd>
              <p>
                {binding.attestation_allowed
                  ? "Approved personal statements are accepted."
                  : "Use independently approved source material."}
              </p>
              {binding.empty_reference_allowed && (
                <p>An explicitly approved empty reference is accepted.</p>
              )}
              {binding.fact_supply_verified && (
                <p>The checked scope requires the referenced facts.</p>
              )}
            </dd>
          </div>
        )}
      </dl>
      {binding.mode === "continuous" && (
        <p>
          Approval starts checks on new matching recordings from that point
          forward.
        </p>
      )}
      {previous && priorScope && priorScope.id !== binding.source_id && (
        <p>Previously applied to {sourceLabel(priorScope, sources)}.</p>
      )}
      {previous && previous.source !== draft.source && (
        <details className="content-field">
          <summary>Compare recorded source</summary>
          <div className="rule-review-sources">
            <div>
              <h3>Active source</h3>
              <pre className="recorded-text">{previous.source}</pre>
            </div>
            <div>
              <h3>Proposed source</h3>
              <pre className="recorded-text">{draft.source}</pre>
            </div>
          </div>
        </details>
      )}
      <button
        type="button"
        className="button primary self-start"
        disabled={busy}
        onClick={approve}
      >
        Approve rule
      </button>
    </section>
  );
}
