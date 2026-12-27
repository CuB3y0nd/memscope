import { Link } from "@tanstack/react-router";
import { findingHeadline } from "../../evidence/finding-title";
import { findingPath, type FindingEntry } from "../../journal/evidence/finding";

/** Link independently confirmed findings that checked this exact write. */
export function RelatedFindings({ related }: { related: FindingEntry[] }) {
  return (
    <section className="grid gap-2 text-sm" aria-labelledby="related-findings">
      <h2 id="related-findings" className="text-xs font-medium text-muted">
        Other Findings on This Write
      </h2>
      <ul className="grid gap-1.5">
        {related.map((entry) => (
          <li key={findingPath(entry)} className="flex flex-wrap gap-x-2">
            <Link
              className="finding-open"
              to="/findings"
              search={{ finding: findingPath(entry) }}
            >
              {findingHeadline(entry.subject_kind, entry.summary)}
            </Link>
            <span className="text-muted">{entry.check_name}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
