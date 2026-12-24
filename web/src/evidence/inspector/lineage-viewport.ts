import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type PointerEvent,
  type RefObject,
} from "react";

const fit = 1;
const maxZoom = 2.5;
type Point = { x: number; y: number };
type Drag = { id: number; x: number; y: number; left: number; top: number };

/** Keep wheel zoom anchored to the pointer and enable panning at enlarged scales. */
export function useLineageViewport(
  viewport: RefObject<HTMLDivElement | null>,
  world: RefObject<HTMLDivElement | null>,
) {
  const view = useRef<{ scale: number; target?: Point }>({ scale: fit });
  const drag = useRef<Drag | null>(null);
  const [scale, setScale] = useState(fit);
  const [height, setHeight] = useState(0);
  const [panning, setPanning] = useState(false);

  const zoomTo = useCallback(
    (element: HTMLDivElement, requested: number, anchor?: Point) => {
      const next = Math.min(maxZoom, Math.max(fit, requested));
      const previous = view.current.scale;
      if (next === previous) return false;
      const x = anchor?.x ?? element.clientWidth / 2;
      const y = anchor?.y ?? element.clientHeight / 2;
      const ratio = next / previous;
      const left = view.current.target?.x ?? element.scrollLeft;
      const top = view.current.target?.y ?? element.scrollTop;
      view.current = {
        scale: next,
        target: {
          x: Math.max(0, (left + x) * ratio - x),
          y: Math.max(0, (top + y) * ratio - y),
        },
      };
      setScale(next);
      return true;
    },
    [],
  );

  useLayoutEffect(() => {
    const target = view.current.target;
    if (!target) return;
    view.current = { scale };
    viewport.current?.scrollTo(target.x, target.y);
  }, [scale, viewport]);

  useEffect(() => {
    const element = viewport.current;
    const content = world.current;
    if (!element || !content) return;
    const resize = new ResizeObserver(([entry]) => {
      setHeight(entry?.borderBoxSize[0]?.blockSize ?? content.offsetHeight);
    });
    resize.observe(content);
    function onWheel(event: WheelEvent) {
      if (
        !element ||
        event.ctrlKey ||
        event.metaKey ||
        !event.cancelable ||
        Math.abs(event.deltaX) > Math.abs(event.deltaY)
      )
        return;
      const size =
        event.deltaMode === 1
          ? 16
          : event.deltaMode === 2
            ? element.clientHeight
            : 1;
      const next = view.current.scale * Math.exp(-event.deltaY * size * 0.002);
      const bounds = element.getBoundingClientRect();
      if (
        zoomTo(element, next, {
          x: event.clientX - bounds.left,
          y: event.clientY - bounds.top,
        }) ||
        (next > maxZoom && view.current.scale === maxZoom)
      ) {
        event.preventDefault();
      }
    }
    element.addEventListener("wheel", onWheel, { passive: false });
    return () => {
      element.removeEventListener("wheel", onWheel);
      resize.disconnect();
    };
  }, [viewport, world, zoomTo]);

  function startPan(event: PointerEvent<HTMLDivElement>) {
    if (
      scale === fit ||
      event.pointerType !== "mouse" ||
      event.button !== 0 ||
      (event.target instanceof Element &&
        event.target.closest("a, button, input, textarea, select"))
    )
      return;
    const element = event.currentTarget;
    drag.current = {
      id: event.pointerId,
      x: event.clientX,
      y: event.clientY,
      left: element.scrollLeft,
      top: element.scrollTop,
    };
    event.preventDefault();
    element.setPointerCapture(event.pointerId);
    setPanning(true);
  }

  function pan(event: PointerEvent<HTMLDivElement>) {
    const start = drag.current;
    if (start?.id !== event.pointerId) return;
    event.currentTarget.scrollTo(
      start.left + start.x - event.clientX,
      start.top + start.y - event.clientY,
    );
  }

  function stopPan() {
    drag.current = null;
    setPanning(false);
  }

  function zoomFromControls(next: number) {
    if (viewport.current) zoomTo(viewport.current, next);
  }

  return {
    scale,
    height,
    panning,
    startPan,
    pan,
    stopPan,
    zoomed: scale > fit,
    atMax: scale === maxZoom,
    zoomIn: () => {
      zoomFromControls(scale * 1.25);
    },
    zoomOut: () => {
      zoomFromControls(scale / 1.25);
    },
    reset: () => {
      zoomFromControls(fit);
    },
  };
}
