/** Reserve the chart body while the first Overview response is pending. */
export function ChartLoading({ kind }: { kind: "outcome" | "usage" }) {
  return (
    <div className="chart-loading" data-kind={kind} aria-hidden="true">
      <div className="chart-loading-metrics">
        {Array.from({ length: kind === "usage" ? 3 : 2 }, (_, index) => (
          <span key={index} />
        ))}
      </div>
      <div className="chart-loading-plot" />
    </div>
  );
}
