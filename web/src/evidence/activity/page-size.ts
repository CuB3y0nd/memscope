import { useLayoutEffect, useState, type RefObject } from "react";

/** Size a fresh timeline page to the available vertical workspace. */
export function useActivityPageSize(panel: RefObject<HTMLElement | null>) {
  const [size, setSize] = useState<number>();

  useLayoutEffect(() => {
    const measure = () => {
      if (!panel.current) return;
      const top = panel.current.getBoundingClientRect().top + window.scrollY;
      const rowHeight = Number.parseFloat(
        getComputedStyle(panel.current).getPropertyValue(
          "--activity-row-height",
        ),
      );
      const viewport = window.innerHeight - top;
      // Leave room for the page controls and the Workbench bottom gutter.
      const rows = Math.ceil((viewport - 72) / rowHeight);
      setSize(Math.min(100, Math.max(6, rows)));
    };
    measure();
    window.addEventListener("resize", measure);
    return () => {
      window.removeEventListener("resize", measure);
    };
  }, [panel]);

  return size;
}
