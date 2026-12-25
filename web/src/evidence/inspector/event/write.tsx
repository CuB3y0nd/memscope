import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { ArrowUpRight } from "lucide-react";
import {
  findingPath,
  type FindingDetail,
} from "../../../journal/evidence/finding";
import { ReadError } from "../../../ui/status";
import { findingHeadline } from "../../finding-title";
import { writeFindingsQuery } from "../../finding-inbox";

/** Link only public Findings for this exact write. */
export function WriteFindings({
  source,
  write,
  historical,
  checkedFinding,
}: {
  source: string;
  write: string;
  historical: boolean;
  checkedFinding: FindingDetail | undefined;
}) {
  const findings = useQuery({
    ...writeFindingsQuery(source, write),
    enabled: !historical,
  });
  const current =
    !historical && findings.isSuccess ? findings.data.findings : [];
  const related = checkedFinding
    ? [
        {
          ...checkedFinding.finding,
          summary: checkedFinding.explanation?.reason ?? null,
        },
      ]
    : current;
  return (
    <>
      {!historical && findings.isError && <ReadError error={findings.error} />}
      {related.length > 0 && (
        <nav aria-label="Related findings" className="grid gap-1">
          <ul className="grid gap-1">
            {related.map((finding) => (
              <li key={findingPath(finding)}>
                <Link
                  className="evidence-link"
                  to="/findings"
                  search={{ finding: findingPath(finding) }}
                >
                  {findingHeadline(finding.subject_kind, finding.summary)}
                  <ArrowUpRight aria-hidden="true" size={13} />
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      )}
    </>
  );
}
