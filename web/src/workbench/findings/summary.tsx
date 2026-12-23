import { Disclosure } from "../../ui/disclosure";
import { Link } from "@tanstack/react-router";
import {
  type FindingDetail,
  findingPath,
} from "../../journal/evidence/finding";
import { checkLabel } from "../../checks/approval";
import { ApprovedCheck } from "../../checks/explanation";
import { FindingExplanation } from "./explanation";
import { FindingInvestigation } from "./investigation";
import { investigationStage, reasonText } from "./status";
import { FindingProposal } from "./proposal";
import { FindingMemoryUse } from "./memory-use";

/** Explain a confirmed check and link the same Finding to investigation and verification. */
export function FindingSummary({ detail }: { detail: FindingDetail }) {
  const { finding, current } = detail;
  const selection = findingPath(finding);
  const progress =
    current && !finding.has_comparison ? finding.investigation : null;
  const stage = progress && investigationStage(progress);
  return (
    <section
      className="surface investigation-panel"
      aria-label="Finding summary"
      id="finding-assessment"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="detail-stack">
          <h2 className="text-xl font-semibold">
            {current
              ? finding.subject_kind === "mutation"
                ? "Potential source discrepancy"
                : "Check violation"
              : "Historical check violation"}
          </h2>
          <p className="text-muted">
            Checked{" "}
            <time dateTime={finding.checked_at}>
              {new Date(finding.checked_at).toLocaleString()}
            </time>
          </p>
        </div>
        {stage && (
          <span
            className="finding-stage"
            data-stage={stage.group}
            role="status"
          >
            {stage.label}
          </span>
        )}
        {finding.has_comparison && (
          <Link
            className="button primary"
            to="/findings"
            search={{ view: "verification", finding: selection }}
          >
            View comparison
          </Link>
        )}
      </div>
      <FindingExplanation detail={detail} />
      {progress?.stage === "stopped" && (
        <section
          className="detail-stack border-t border-rule pt-4"
          aria-label="Why work stopped"
        >
          <h3>Why work stopped</h3>
          <ul className="grid gap-1 text-sm">
            {progress.reasons.map((reason) => (
              <li key={reason}>{reasonText(reason)}</li>
            ))}
          </ul>
        </section>
      )}
      {current && <FindingProposal selection={selection} />}
      {current && finding.subject_kind === "mutation" && (
        <FindingMemoryUse selection={selection} />
      )}
      {current && (
        <FindingInvestigation key={selection} selection={selection} />
      )}
      <Disclosure className="content-field" label="What was checked">
        <div className="content-part detail-stack">
          <p className="font-medium">{checkLabel(finding.check_name)}</p>
          <ApprovedCheck check={finding.check} />
        </div>
      </Disclosure>
      <div className="flex flex-wrap gap-x-5 gap-y-2">
        <Link
          className="evidence-link"
          to="/findings"
          search={{ view: "evidence", finding: selection }}
        >
          See the evidence
        </Link>
      </div>
    </section>
  );
}
