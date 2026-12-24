import { ArrowLeft } from "lucide-react";
import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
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
  const workspace = useRef<HTMLDivElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const back = useRef<HTMLButtonElement>(null);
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

  useEffect(() => {
    const graph = workspace.current;
    if (!graph) return;
    let lastTime = 0;
    let direction = 0;
    let travel = 0;
    let stepped = false;

    function wheel(event: WheelEvent) {
      if (
        !event.cancelable ||
        event.ctrlKey ||
        event.metaKey ||
        Math.abs(event.deltaY) <= Math.abs(event.deltaX) ||
        !(event.target instanceof Element) ||
        !event.target.closest(".lineage-canvas")
      )
        return;
      const sign = Math.sign(event.deltaY);
      if (sign !== direction || event.timeStamp - lastTime > 180) {
        direction = sign;
        travel = 0;
        stepped = false;
      }
      lastTime = event.timeStamp;
      const trigger =
        sign < 0
          ? event.target
              .closest("[data-lineage-branch]")
              ?.querySelector<HTMLButtonElement>("[data-lineage-enter]")
          : back.current;
      if (!trigger && !stepped) return;

      event.preventDefault();
      if (!trigger || stepped) return;
      const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? 120 : 1;
      travel += Math.abs(event.deltaY) * unit;
      if (travel < 40) return;
      stepped = true;
      trigger.click();
    }

    graph.addEventListener("wheel", wheel, { passive: false });
    return () => {
      graph.removeEventListener("wheel", wheel);
    };
  }, []);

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
      <div className="lineage-workspace" ref={workspace}>
        <div className="lineage-toolbar">
          <h3 ref={heading} tabIndex={-1}>
            {active ? titles[active.target.kind] : "Lineage Graph"}
          </h3>
          {active && (
            <button
              type="button"
              ref={back}
              className="button quiet lineage-back"
              title="Scroll down to go back"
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
