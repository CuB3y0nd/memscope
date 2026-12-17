import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { useState } from "react";
import type { CheckRule } from "../journal/evidence/check";
import { captureRole } from "../journal/settings";
import { useSettings } from "../journal/use-settings";
import { Loading, ReadError } from "../ui/status";
import { ruleLabel, useApprovedRules } from "./approval";
import { ApprovedRule, useRuleExplanation } from "./explanation";
import { useRuleManagement } from "./management";
import { RegisteredCheckEditor } from "./registered/editor";
import { RunCheckButton } from "./run-check";

const subjects = {
  task_result: "Task results",
  retrieval: "Recalled memories",
  state_observed: "Memory snapshots",
  context_use: "Memory sent to the model",
  mutation: "Memory writes",
};

const modes = { selected: "Selected", continuous: "Continuous" };

/** Review an active approval and its exact specification on a dedicated page. */
export function Rules() {
  const { rule } = useSearch({ from: "/rules" });
  const management = useRuleManagement();
  const navigate = useNavigate();
  const [creating, setCreating] = useState(false);
  const { deployment } = useSettings();
  const sources = deployment?.capture_sources;
  const source =
    sources?.backend_profile?.observations.includes("extract") &&
    sources.backend_profile.observations.includes("write")
      ? sources.backend_source_id
      : undefined;
  const approved = useApprovedRules();
  const bindings = approved.isSuccess ? approved.data : [];
  const selected = rule
    ? bindings.find(
        (binding) =>
          binding.rule.id === rule.id &&
          binding.rule.revision === rule.revision,
      )
    : bindings[0];

  return (
    <main className="rules-page">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h1>Rules</h1>
        <button
          type="button"
          className="button primary"
          disabled={!source}
          onClick={() => {
            setCreating(true);
          }}
        >
          New check
        </button>
      </header>
      {creating && source && (
        <RegisteredCheckEditor
          source={source}
          close={() => {
            setCreating(false);
          }}
          saved={(approval) => {
            setCreating(false);
            void navigate({ to: "/rules", search: { rule: approval } });
          }}
        />
      )}
      {management.isError && <ReadError error={management.error} />}
      {approved.isPending && <Loading>Loading approved rules…</Loading>}
      {approved.isError && <ReadError error={approved.error} />}
      {approved.isSuccess && bindings.length === 0 && (
        <p className="mt-4 text-muted">No approved rules are available.</p>
      )}
      {(bindings.length > 0 || (management.data?.drafts.length ?? 0) > 0) && (
        <div className="rules-layout">
          <nav className="surface" aria-labelledby="approved-rules">
            <div className="section-head">
              <h2 id="approved-rules">Approved rules</h2>
            </div>
            <ul className="divide-y divide-rule">
              {bindings.map((binding) => (
                <li key={binding.rule.id}>
                  <Link
                    className="rule-selector"
                    to="/rules"
                    search={{ rule: binding.rule }}
                    data-selected={binding === selected}
                    aria-current={binding === selected ? "true" : undefined}
                  >
                    {ruleLabel(binding.name)}
                    <span className="block text-sm font-normal text-muted">
                      {subjects[binding.subject_kind]} · {modes[binding.mode]}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
            {management.isSuccess && management.data.drafts.length > 0 && (
              <>
                <div className="section-head">
                  <h2>Drafts</h2>
                </div>
                <ul className="divide-y divide-rule">
                  {management.data.drafts.map(({ draft, title }) => (
                    <li key={draft.id}>
                      <Link
                        to="/rules/edit"
                        search={{ draft: draft.id }}
                        className="rule-selector"
                      >
                        {title}
                      </Link>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </nav>
          {selected ? (
            <RuleDetail
              key={`${selected.rule.id}/${selected.rule.revision}`}
              binding={selected}
            />
          ) : rule ? (
            <p className="text-muted">
              This approval is no longer in the active list. Select an approved
              rule to continue.
            </p>
          ) : null}
        </div>
      )}
    </main>
  );
}

function RuleDetail({ binding }: { binding: CheckRule }) {
  const { deployment } = useSettings();
  const navigate = useNavigate();
  const [editing, setEditing] = useState(false);
  const definition = useRuleExplanation(binding.rule);
  const editable = definition.isSuccess && "declaration" in definition.data;
  const registered =
    definition.isSuccess && "statement" in definition.data
      ? definition.data
      : undefined;
  const continuous = binding.mode === "continuous";

  return (
    <article className="surface" aria-labelledby="rule-title">
      <div className="section-head">
        <h2 id="rule-title">{ruleLabel(binding.name)}</h2>
        {registered ? (
          <button
            type="button"
            className="button quiet"
            onClick={() => {
              setEditing(true);
            }}
          >
            Edit check
          </button>
        ) : (
          editable && (
            <Link
              to="/rules/edit"
              search={{ rule: binding.rule }}
              className="button quiet"
            >
              Edit rule
            </Link>
          )
        )}
      </div>
      {editing && registered && (
        <RegisteredCheckEditor
          source={binding.source_id}
          existing={{ binding, definition: registered }}
          close={() => {
            setEditing(false);
          }}
          saved={(approval) => {
            setEditing(false);
            void navigate({ to: "/rules", search: { rule: approval } });
          }}
          disabled={() => {
            setEditing(false);
            void navigate({ to: "/rules", search: {} });
          }}
        />
      )}
      <div className="section-body detail-stack">
        <section aria-labelledby="rule-binding">
          <h3 id="rule-binding">Binding</h3>
          <dl className="rule-binding">
            <div>
              <dt>Checks</dt>
              <dd>{subjects[binding.subject_kind]}</dd>
            </div>
            {deployment?.capture_sources && (
              <div>
                <dt>Source</dt>
                <dd>
                  {captureRole(binding.source_id, deployment.capture_sources)}
                </dd>
              </div>
            )}
            <div>
              <dt>Trigger</dt>
              <dd>
                {registered ? (
                  continuous ? (
                    "When a memory is written"
                  ) : (
                    "When I select a recording"
                  )
                ) : (
                  <>
                    <p className="font-medium">{modes[binding.mode]}</p>
                    <p className="text-muted">
                      {continuous
                        ? "Automatically checks matching recordings received after approval."
                        : "Checks recordings when explicitly selected."}
                    </p>
                  </>
                )}
              </dd>
            </div>
            {binding.parameter !== null && (
              <div>
                <dt>Reference</dt>
                <dd>Requires independently approved reference material.</dd>
              </div>
            )}
          </dl>
          {(!registered || !continuous) && (
            <RunCheckButton entry={{ rule: binding }} />
          )}
        </section>
        <section aria-labelledby="rule-specification">
          <h3 id="rule-specification">
            {editable ? "Specification" : "What this checks"}
          </h3>
          <ApprovedRule rule={binding.rule} showSource={editable} />
        </section>
      </div>
    </article>
  );
}
