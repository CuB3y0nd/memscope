import { Minus, Plus } from "lucide-react";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";

import { useLineageViewport } from "./lineage-viewport";

const relations = ["revision", "extraction", "use", "state"] as const;
type Relation = (typeof relations)[number];
type Edge = { from: string; to: string; relation: Relation; path: string };

function readEdges(surface: HTMLElement, scale: number): Edge[] {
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
          path: `M ${(start / scale).toFixed(1)} ${(y / scale).toFixed(1)} H 4 V ${(dy / scale).toFixed(1)} H ${(end / scale).toFixed(1)}`,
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
        path: `M ${(x / scale).toFixed(1)} ${(y / scale).toFixed(1)} V ${(mid / scale).toFixed(1)} H ${(dx / scale).toFixed(1)} V ${(dy / scale).toFixed(1)}`,
      });
    }
  }
  return edges;
}

/** Route recorded relations between flexibly sized HTML nodes in the Inspector. */
export function LineageCanvas({ children }: { children: ReactNode }) {
  const surface = useRef<HTMLDivElement>(null);
  const world = useRef<HTMLDivElement>(null);
  const viewport = useRef<HTMLDivElement>(null);
  const zoom = useLineageViewport(viewport, world);
  const arrowId = useId();
  const [edges, setEdges] = useState<Edge[]>([]);
  const [hover, setHover] = useState<string>();
  const [focused, setFocused] = useState<string>();
  useEffect(() => {
    const content = surface.current;
    if (!content) return;
    function update() {
      if (!content || !world.current) return;
      const transform = getComputedStyle(world.current).transform;
      const scale = new DOMMatrixReadOnly(
        transform === "none" ? undefined : transform,
      ).a;
      setEdges(readEdges(content, scale));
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
  }, [world]);
  const active = hover ?? focused;
  function nodeAt(target: EventTarget | null) {
    return target instanceof Element
      ? target.closest<HTMLElement>("[data-node]")?.dataset["node"]
      : undefined;
  }
  return (
    <div className="lineage-workspace">
      <div className="lineage-toolbar">
        <h3>Lineage Graph</h3>
        <div className="lineage-zoom" role="group" aria-label="Graph zoom">
          <button
            type="button"
            className="button quiet icon-button"
            onClick={zoom.zoomOut}
            disabled={!zoom.zoomed}
            title="Zoom out"
            aria-label="Zoom out"
          >
            <Minus size={14} aria-hidden="true" />
          </button>
          <button
            type="button"
            className="button quiet lineage-reset"
            onClick={zoom.reset}
            disabled={!zoom.zoomed}
            title="Reset zoom"
            aria-label="Reset zoom"
          >
            {Math.round(zoom.scale * 100)}%
          </button>
          <button
            type="button"
            className="button quiet icon-button"
            onClick={zoom.zoomIn}
            disabled={zoom.atMax}
            title="Zoom in"
            aria-label="Zoom in"
          >
            <Plus size={14} aria-hidden="true" />
          </button>
        </div>
      </div>
      <div className="lineage-canvas" data-focused={active}>
        <div
          ref={viewport}
          className="lineage-viewport"
          role="region"
          aria-label="Lineage canvas"
          title="Scroll to zoom · Drag to move"
          tabIndex={zoom.zoomed ? 0 : undefined}
          data-zoomed={zoom.zoomed}
          data-panning={zoom.panning}
          style={zoom.zoomed ? { height: zoom.height } : undefined}
          onPointerDown={zoom.startPan}
          onPointerMove={zoom.pan}
          onLostPointerCapture={zoom.stopPan}
        >
          <div
            style={
              zoom.zoomed
                ? {
                    width: `${String(zoom.scale * 100)}%`,
                    height: zoom.height * zoom.scale,
                  }
                : undefined
            }
          >
            <div
              ref={world}
              className="lineage-world"
              style={
                zoom.zoomed
                  ? {
                      width: `${String(100 / zoom.scale)}%`,
                      transform: `scale(${String(zoom.scale)})`,
                    }
                  : undefined
              }
            >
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
        </div>
      </div>
    </div>
  );
}
