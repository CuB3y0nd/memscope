import { ArrowLeft } from "lucide-react";
import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { LineageCanvas } from "./lineage-canvas";
import { OpenLineageBranch, type LineageTarget } from "./lineage-branch";
import { LineageSubgraph } from "./lineage-subgraphs";

const titles = {
  extraction: "Extraction",
  request: "Model use",
  recall: "Native recall",
} satisfies Record<LineageTarget["kind"], string>;

type Level = { target: LineageTarget; trigger: HTMLButtonElement };

/** Navigate between the overview and exact evidence subgraphs without changing the Inspector route. */
export function LineageNavigator({ children }: { children: ReactNode }) {
  const [levels, setLevels] = useState<Level[]>([]);
  const heading = useRef<HTMLHeadingElement>(null);
  const restoring = useRef<HTMLButtonElement | null>(null);
  const active = levels.at(-1);
  const parent = levels.at(-2);

  useLayoutEffect(() => {
    if (restoring.current) {
      restoring.current.focus();
      restoring.current = null;
    } else if (levels.length > 0) {
      heading.current?.focus();
    }
  }, [levels]);

  function enter(target: LineageTarget, trigger: HTMLButtonElement) {
    setLevels((current) => [...current, { target, trigger }]);
  }

  function leave() {
    if (!active) return;
    restoring.current = active.trigger;
    setLevels(levels.slice(0, -1));
  }

  return (
    <OpenLineageBranch.Provider value={enter}>
      <div className="lineage-workspace">
        <div className="lineage-toolbar">
          <h3 ref={heading} tabIndex={-1}>
            {active ? titles[active.target.kind] : "Lineage Graph"}
          </h3>
          {active && (
            <button
              type="button"
              className="button quiet lineage-back"
              onClick={leave}
            >
              <ArrowLeft size={14} aria-hidden="true" />
              {parent
                ? `Back to ${titles[parent.target.kind]}`
                : "Back to Lineage Graph"}
            </button>
          )}
        </div>
        <div hidden={Boolean(active)}>
          <LineageCanvas>{children}</LineageCanvas>
        </div>
        {levels.map(({ target }, index) => (
          <div
            key={`${target.kind}:${target.source}:${target.event}`}
            hidden={index !== levels.length - 1}
          >
            <LineageSubgraph target={target} />
          </div>
        ))}
      </div>
    </OpenLineageBranch.Provider>
  );
}
