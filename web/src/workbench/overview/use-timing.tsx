import { Link } from "@tanstack/react-router";
import { findingHeadline } from "../../evidence/finding-title";
import { EvidenceLink } from "../../evidence/links";
import { findingPath } from "../../journal/evidence/finding";
import { capturedEvent } from "../../journal/evidence/references";
import type { OverviewData } from "../../journal/overview";
import { duration } from "./format";

function timing(seconds: string) {
  const delta = BigInt(seconds);
  if (delta === 0n) return "Recorded within one second";
  const elapsed = duration(((delta < 0n ? -delta : delta) * 1000n).toString());
  return delta > 0n
    ? `Finding recorded ${elapsed} before receipt`
    : `Finding recorded ${elapsed} after receipt`;
}

/** Compare when the Finding was decided with when its verified use was received. */
export function UseTiming({ uses }: { uses: OverviewData["use_timing"] }) {
  if (!uses.length) return null;
  return (
    <section
      className="surface dashboard-panel use-timing"
      aria-labelledby="use-timing"
    >
      <header className="section-head">
        <h2 id="use-timing">Finding to Recorded Use</h2>
      </header>
      <p className="use-timing-note">
        Timing uses the Journal receipt of the verified model request. Capture
        delays can shift this interval.
      </p>
      <ul>
        {uses.map(({ finding, subject_kind, summary, evidence, seconds }) => {
          const path = findingPath(finding);
          return (
            <li key={path}>
              <div>
                <Link
                  to="/findings"
                  search={{ finding: path }}
                  className="font-medium hover:underline"
                >
                  {findingHeadline(subject_kind, summary)}
                </Link>
                <p className="text-xs text-muted">{timing(seconds)}</p>
              </div>
              <EvidenceLink
                reference={capturedEvent(
                  evidence.context.source_id,
                  evidence.context.event_id,
                  evidence.through,
                )}
              >
                Model request
              </EvidenceLink>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
