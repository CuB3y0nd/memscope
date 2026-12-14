import { Link, useSearch } from "@tanstack/react-router";
import { useCanManageRules } from "../app/session-context";
import type { CheckRule } from "../journal/evidence/check";
import { captureRole } from "../journal/settings";
import { useSettings } from "../journal/use-settings";
import { Loading, ReadError } from "../ui/status";
import { ruleLabel, useApprovedRules } from "./approval";
import { ApprovedRule } from "./explanation";
import { useRuleManagement } from "./management";
import { RunCheckButton } from "./run-check";

const subjects = {
  task_result: "Task results",
  retrieval: "Recalled memories",
  state_observed: "Memory snapshots",
  context_use: "Memory sent to the model",
};

const modes = { selected: "Selected", continuous: "Continuous" };

/** Review an active approval and its exact specification on a dedicated page. */
export function Rules() {
  const { rule } = useSearch({ from: "/rules" });
  const canManage = useCanManageRules();
  const management = useRuleManagement();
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
        {canManage && (
          <Link to="/rules/edit" search={{}} className="button primary">
            New rule
          </Link>
        )}
      </header>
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
  const canManage = useCanManageRules();
  const continuous = binding.mode === "continuous";

  return (
    <article className="surface" aria-labelledby="rule-title">
      <div className="section-head">
        <h2 id="rule-title">{ruleLabel(binding.name)}</h2>
        {canManage && (
          <Link
            to="/rules/edit"
            search={{ rule: binding.rule }}
            className="button quiet"
          >
            Edit rule
          </Link>
        )}
      </div>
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
              <dt>Evaluation mode</dt>
              <dd>
                <p className="font-medium">{modes[binding.mode]}</p>
                <p className="text-muted">
                  {continuous
                    ? "Automatically checks matching recordings received after approval."
                    : "Checks recordings when explicitly selected."}
                </p>
              </dd>
            </div>
            {binding.parameter !== null && (
              <div>
                <dt>Reference</dt>
                <dd>Requires independently approved reference material.</dd>
              </div>
            )}
          </dl>
          <RunCheckButton entry={{ rule: binding }} />
        </section>
        <section aria-labelledby="rule-specification">
          <h3 id="rule-specification">Specification</h3>
          <ApprovedRule rule={binding.rule} showSource />
        </section>
      </div>
    </article>
  );
}
