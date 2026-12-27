/** Show the scope of a grouped Finding independently of its workflow status. */
export function FindingConcernTag({ count }: { count: number }) {
  if (count < 2) return null;
  return (
    <span className="finding-concern-tag">{`${String(count)} concerns`}</span>
  );
}
