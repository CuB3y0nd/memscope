import { skipToken, useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { ArrowUpRight } from "lucide-react";
import { readJournal } from "../../../journal/client";
import {
  findingInbox,
  findingPath,
  type FindingDetail,
} from "../../../journal/evidence/finding";
import { ReadError, Unknown } from "../../../ui/status";
import { findingHeadline } from "../../../workbench/findings/title";

/** Show the exact stored write and link to its public Findings. */
export function WriteDetail({
  source,
  write,
  text,
  extractionVerified,
  historical,
  checkedFinding,
}: {
  source: string;
  write: string;
  text: string | null;
  extractionVerified: boolean;
  historical: boolean;
  checkedFinding: FindingDetail | undefined;
}) {
  const findings = useQuery({
    queryKey: ["write-findings", source, write],
    queryFn: historical
      ? skipToken
      : ({ signal }) =>
          readJournal(
            `findings?${new URLSearchParams({ source_id: source, event_id: write })}`,
            findingInbox,
            signal,
          ),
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
    <section className="detail-stack" aria-label="Memory write evidence">
      <div className="evidence-quotes">
        <figure>
          <figcaption>Stored memory</figcaption>
          {text === null ? (
            <Unknown>Content is unavailable.</Unknown>
          ) : (
            <blockquote className="max-h-48 overflow-auto wrap-anywhere whitespace-pre-wrap">
              {text || "Empty."}
            </blockquote>
          )}
        </figure>
      </div>
      {!historical && findings.isError && <ReadError error={findings.error} />}
      {related.length > 0 && (
        <nav aria-label="Related findings" className="grid gap-1">
          <p className="text-xs font-semibold text-warn">
            {related.length === 1 ? "Finding" : "Findings"}
          </p>
          <ul className="grid gap-1">
            {related.map((finding) => (
              <li key={findingPath(finding)}>
                <Link
                  className="evidence-link"
                  to="/workbench"
                  search={{ view: "summary", finding: findingPath(finding) }}
                >
                  {findingHeadline(finding.subject_kind, finding.summary)}
                  <ArrowUpRight aria-hidden="true" size={13} />
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      )}
      {!historical && !extractionVerified && (
        <Unknown>No extraction could be verified for this write.</Unknown>
      )}
    </section>
  );
}
