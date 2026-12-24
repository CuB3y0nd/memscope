import { useEffect, useId, useRef, useState, type ReactNode } from "react";

const relations = ["revision", "extraction", "use", "state"] as const;
type Relation = (typeof relations)[number];
type Edge = { from: string; to: string; relation: Relation; path: string };

function readEdges(surface: HTMLElement): Edge[] {
  const region = surface.getBoundingClientRect();
  const nodes = new Map<string, HTMLElement>();
  for (const element of surface.querySelectorAll<HTMLElement>("[data-node]")) {
    if (element.dataset["node"]) nodes.set(element.dataset["node"], element);
  }
  const edges: Edge[] = [];
  for (const [id, element] of nodes) {
    const target = element.getBoundingClientRect();
    for (const relation of relations) {
      const from = element.getAttribute(`data-from-${relation}`);
      const source = from === null ? undefined : nodes.get(from);
      if (!source || from === null) continue;
      const origin = source.getBoundingClientRect();
      if (relation === "state") {
        const start = origin.left - region.left;
        const end = target.left - region.left - 2;
        const y = origin.top + origin.height / 2 - region.top;
        const dy = target.top + target.height / 2 - region.top;
        edges.push({
          from,
          to: id,
          relation,
          path: `M ${start.toFixed(1)} ${y.toFixed(1)} H 4 V ${dy.toFixed(1)} H ${end.toFixed(1)}`,
        });
        continue;
      }
      if (
        target.left >= origin.right &&
        target.top < origin.bottom &&
        target.bottom > origin.top
      ) {
        const x = origin.right - region.left;
        const y = origin.top + origin.height / 2 - region.top;
        const dx = target.left - region.left - 2;
        const dy = target.top + target.height / 2 - region.top;
        const mid = x + (dx - x) / 2;
        edges.push({
          from,
          to: id,
          relation,
          path: `M ${x.toFixed(1)} ${y.toFixed(1)} H ${mid.toFixed(1)} V ${dy.toFixed(1)} H ${dx.toFixed(1)}`,
        });
        continue;
      }
      const sourceX = origin.left + origin.width / 2;
      const targetX = target.left + target.width / 2;
      const offset =
        targetX === sourceX ? 0 : Math.sign(targetX - sourceX) * 10;
      const x = sourceX + offset - region.left;
      const y = origin.bottom - region.top;
      const dx = targetX - offset - region.left;
      const dy = target.top - region.top - 2;
      if (dy <= y) continue;
      const mid = y + (dy - y) / 2;
      edges.push({
        from,
        to: id,
        relation,
        path: `M ${x.toFixed(1)} ${y.toFixed(1)} V ${mid.toFixed(1)} H ${dx.toFixed(1)} V ${dy.toFixed(1)}`,
      });
    }
  }
  return edges;
}

/** Route recorded relations between flexibly sized HTML nodes. */
export function LineageCanvas({ children }: { children: ReactNode }) {
  const surface = useRef<HTMLDivElement>(null);
  const arrowId = useId();
  const [edges, setEdges] = useState<Edge[]>([]);
  const [hover, setHover] = useState<string>();
  const [focused, setFocused] = useState<string>();
  useEffect(() => {
    const content = surface.current;
    if (!content) return;
    function update() {
      if (content) setEdges(readEdges(content));
    }
    const resize = new ResizeObserver(update);
    function observe() {
      resize.disconnect();
      if (!content) return;
      resize.observe(content);
      for (const node of content.querySelectorAll<HTMLElement>("[data-node]")) {
        resize.observe(node);
      }
      update();
    }
    const changes = new MutationObserver(observe);
    changes.observe(content, {
      subtree: true,
      childList: true,
      attributes: true,
      attributeFilter: relations.map((relation) => `data-from-${relation}`),
    });
    observe();
    return () => {
      resize.disconnect();
      changes.disconnect();
    };
  }, []);
  const active = hover ?? focused;
  function nodeAt(target: EventTarget | null) {
    return target instanceof Element
      ? target.closest<HTMLElement>("[data-node]")?.dataset["node"]
      : undefined;
  }
  return (
    <div className="lineage-canvas" data-focused={active}>
      <div className="lineage-world">
        <svg className="lineage-wires" aria-hidden="true">
          <defs>
            <marker
              id={arrowId}
              viewBox="0 0 7 7"
              refX="6"
              refY="3.5"
              markerWidth="6"
              markerHeight="6"
              orient="auto"
              markerUnits="userSpaceOnUse"
            >
              <path d="M 0 0 L 7 3.5 L 0 7 Z" fill="context-stroke" />
            </marker>
          </defs>
          {edges.map((edge) => (
            <path
              key={`${edge.from}:${edge.to}:${edge.relation}`}
              d={edge.path}
              data-relation={edge.relation}
              data-active={active === edge.from || active === edge.to}
              markerEnd={`url(#${arrowId})`}
            />
          ))}
        </svg>
        <div
          ref={surface}
          className="lineage-board"
          onPointerOver={(event) => {
            setHover(nodeAt(event.target));
          }}
          onPointerLeave={() => {
            setHover(undefined);
          }}
          onFocus={(event) => {
            setHover(undefined);
            setFocused(nodeAt(event.target));
          }}
          onBlur={(event) => {
            setFocused(nodeAt(event.relatedTarget));
          }}
        >
          {children}
        </div>
      </div>
    </div>
  );
}
