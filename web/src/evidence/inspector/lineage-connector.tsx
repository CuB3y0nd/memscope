import { linkVertical } from "d3-shape";

const curve = linkVertical();

/** Connect the selected version to two visible request groups. */
export function LineageFork() {
  return (
    <svg
      className="lineage-join"
      viewBox="0 0 100 24"
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      {[25, 75].map((x) => (
        <path
          key={x}
          d={
            curve({
              source: [50, 0],
              target: [x, 24],
            }) ?? undefined
          }
          vectorEffect="non-scaling-stroke"
        />
      ))}
    </svg>
  );
}
