import { createContext, useContext } from "react";

/** Exact authorized references that can open a deeper lineage graph. */
export type LineageTarget =
  | { kind: "extraction"; source: string; event: string; version: string }
  | {
      kind: "request";
      source: string;
      run: string;
      event: string;
      version: string;
    }
  | {
      kind: "recall";
      source: string;
      event: string;
      submitted: number[];
      selected: number[];
    };

type OpenBranch = (target: LineageTarget, trigger: HTMLButtonElement) => void;

/** Supply the current Navigator to branch controls inside its graphs. */
export const OpenLineageBranch = createContext<OpenBranch | undefined>(
  undefined,
);

/** Open an evidence subgraph through its explicit navigation control. */
export function LineageBranch({
  target,
  label,
}: {
  target: LineageTarget;
  label: string;
}) {
  const open = useContext(OpenLineageBranch);
  if (!open) return null;
  return (
    <button
      type="button"
      className="button quiet lineage-branch-button"
      aria-label={label}
      onClick={(event) => {
        open(target, event.currentTarget);
      }}
    >
      Explore
    </button>
  );
}
