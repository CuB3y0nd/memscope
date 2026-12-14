import { skipToken, useQuery } from "@tanstack/react-query";
import { Link, useSearch } from "@tanstack/react-router";
import { useCanManageRules } from "../../app/session-context";
import { readJournal } from "../../journal/client";
import { managedRule, ruleDraft } from "../../journal/specifications";
import { Loading, ReadError } from "../../ui/status";
import { useRuleManagement } from "../management";
import { RuleEditor } from "./rule-editor";

/** Open an authorized draft, active rule, or empty editing session. */
export function RuleEditorPage() {
  const { draft, rule } = useSearch({ from: "/rules/edit" });
  const allowed = useCanManageRules();
  const management = useRuleManagement();
  const saved = useQuery({
    queryKey: ["rule-draft", draft],
    queryFn:
      allowed && draft
        ? ({ signal }) =>
            readJournal(
              `specifications/drafts/${encodeURIComponent(draft)}`,
              ruleDraft,
              signal,
            )
        : skipToken,
  });
  const current = saved.data?.replaces ?? rule;
  const original = useQuery({
    queryKey: ["managed-rule", current],
    queryFn:
      allowed && current
        ? ({ signal }) =>
            readJournal(
              `specifications/${encodeURIComponent(current.id)}/${current.revision}/binding`,
              managedRule,
              signal,
            )
        : skipToken,
  });
  const loading =
    management.isPending ||
    (draft && saved.isPending) ||
    (current && original.isPending);
  const error = management.error ?? saved.error ?? original.error;
  return (
    <main className="rules-page pb-8">
      <Link to="/rules" search={{}} className="evidence-link">
        Back to rules
      </Link>
      <h1 className="mt-3">
        {draft ? "Edit draft" : rule ? "Edit rule" : "New rule"}
      </h1>
      {!allowed ? (
        <p className="mt-4 text-muted">
          Rule editing requires a rule manager account.
        </p>
      ) : error ? (
        <ReadError error={error} />
      ) : loading || !management.data ? (
        <Loading>Loading the rule editor…</Loading>
      ) : (
        <RuleEditor
          key={draft ?? current?.id ?? "new"}
          draft={saved.data}
          prior={
            current && original.data
              ? { rule: current, document: original.data }
              : undefined
          }
          sources={management.data.sources}
        />
      )}
    </main>
  );
}
