import { ZoomIn } from "lucide-react";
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

/** Open the same subgraph by click, keyboard, or a wheel gesture on its node. */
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
      data-lineage-enter=""
      aria-label={label}
      title="Scroll up or click to explore"
      onClick={(event) => {
        open(target, event.currentTarget);
      }}
    >
      <ZoomIn size={14} aria-hidden="true" />
      Explore
    </button>
  );
}
