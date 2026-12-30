import { useEffect, useId, useRef, useState, type ReactNode } from "react";

const relations = [
  "revision",
  "withdrawal",
  "extraction",
  "use",
  "state",
] as const;
type Relation = (typeof relations)[number];
type Edge = { from: string; to: string; relation: Relation; path: string };
type Connection = Omit<Edge, "path">;
type Layout = "gutter" | "sequence";

/** Join consecutive cards across the space between their facing sides. */
function sequencePath(origin: DOMRect, target: DOMRect, region: DOMRect) {
  if (origin.right < target.left) {
    const y =
      (Math.max(origin.top, target.top) +
        Math.min(origin.bottom, target.bottom)) /
        2 -
      region.top;
    return `M ${(origin.right - region.left).toFixed(1)} ${y.toFixed(1)} H ${(target.left - region.left - 2).toFixed(1)}`;
  }
  if (origin.bottom < target.top) {
    const x =
      (Math.max(origin.left, target.left) +
        Math.min(origin.right, target.right)) /
        2 -
      region.left;
    return `M ${x.toFixed(1)} ${(origin.bottom - region.top).toFixed(1)} V ${(target.top - region.top - 2).toFixed(1)}`;
  }
  return undefined;
}

function readEdges(surface: HTMLElement, layout: Layout): Edge[] {
  const region = surface.parentElement?.getBoundingClientRect();
  if (!region?.width) return [];
  const top = region.top;
  const elements = surface.querySelectorAll<HTMLElement>("[data-node]");
  const nodes = new Map<string, DOMRect>();
  for (const element of elements) {
    if (element.dataset["node"])
      nodes.set(element.dataset["node"], element.getBoundingClientRect());
  }
  const connections: Connection[] = [];
  const counts = new Map<string, number>();
  function connect(from: string, to: string, relation: Relation) {
    if (!nodes.has(from) || !nodes.has(to)) return;
    connections.push({ from, to, relation });
    counts.set(from, (counts.get(from) ?? 0) + 1);
    counts.set(to, (counts.get(to) ?? 0) + 1);
  }
  for (const element of elements) {
    const id = element.dataset["node"];
    if (!id) continue;
    for (const relation of relations) {
      const from = element.getAttribute(`data-from-${relation}`);
      if (from) connect(from, id, relation);
    }
    const to = element.dataset["toWithdrawal"];
    if (to) connect(id, to, "withdrawal");
  }

  if (layout === "sequence") {
    return connections.flatMap((connection) => {
      const origin = nodes.get(connection.from);
      const target = nodes.get(connection.to);
      const path = origin && target && sequencePath(origin, target, region);
      return path ? [{ ...connection, path }] : [];
    });
  }

  const used = new Map<string, number>();
  function port(id: string, rect: DOMRect) {
    const slot = used.get(id) ?? 0;
    used.set(id, slot + 1);
    const gaps = (counts.get(id) ?? 1) - 1;
    const step = Math.min(7, (rect.height - 10) / Math.max(1, gaps));
    return rect.top - top + rect.height / 2 + (slot - gaps / 2) * step;
  }

  const anchored = connections.flatMap((connection) => {
    const origin = nodes.get(connection.from);
    const target = nodes.get(connection.to);
    if (!origin || !target) return [];
    const y = port(connection.from, origin);
    const dy = port(connection.to, target);
    return [
      {
        connection,
        x: origin.left - region.left,
        dx: target.left - region.left,
        y,
        dy,
        start: Math.min(y, dy),
        end: Math.max(y, dy),
      },
    ];
  });
  anchored.sort((a, b) => a.start - b.start);
  // Reuse gutter tracks only when their vertical spans are disjoint.
  const trackEnds: number[] = [];
  return anchored.map(({ connection, x, dx, y, dy, start, end }) => {
    const free = trackEnds.findIndex((last) => last + 4 < start);
    const track = free === -1 ? trackEnds.length : free;
    trackEnds[track] = end;
    const gutter = Math.min(x, dx) - 11 - track * 6;
    return {
      ...connection,
      path: `M ${x.toFixed(1)} ${y.toFixed(1)} H ${gutter.toFixed(1)} V ${dy.toFixed(1)} H ${(dx - 2).toFixed(1)}`,
    };
  });
}

/** Route recorded relations between flexibly sized HTML nodes. */
export function LineageCanvas({
  children,
  layout = "gutter",
}: {
  children: ReactNode;
  layout?: Layout;
}) {
  const surface = useRef<HTMLDivElement>(null);
  const arrowId = useId();
  const [edges, setEdges] = useState<Edge[]>([]);
  const [hover, setHover] = useState<string>();
  const [focused, setFocused] = useState<string>();
  useEffect(() => {
    const content = surface.current;
    if (!content) return;
    let frame = 0;
    function update() {
      if (frame) return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        if (content) setEdges(readEdges(content, layout));
      });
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
      attributeFilter: [
        "data-node",
        "data-to-withdrawal",
        ...relations.map((relation) => `data-from-${relation}`),
      ],
    });
    observe();
    return () => {
      resize.disconnect();
      changes.disconnect();
      cancelAnimationFrame(frame);
    };
  }, [layout]);
  const active = focused ?? hover;
  function nodeAt(target: EventTarget | null) {
    return target instanceof Element
      ? target.closest<HTMLElement>("[data-node]")?.dataset["node"]
      : undefined;
  }
  return (
    <div className="lineage-canvas" data-layout={layout} data-focused={active}>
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
