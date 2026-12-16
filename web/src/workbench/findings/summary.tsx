import { Link } from "@tanstack/react-router";
import { EvidenceLink } from "../../evidence/links";
import {
  type FindingDetail,
  findingPath,
} from "../../journal/evidence/finding";
import { ruleLabel } from "../../rules/approval";
import { ApprovedRule } from "../../rules/explanation";
import { FindingExplanation, FindingWrite } from "./explanation";

/** Explain a confirmed check and link the same Finding to investigation and verification. */
export function FindingSummary({ detail }: { detail: FindingDetail }) {
  const { finding, current } = detail;
  const selection = findingPath(finding);
  return (
    <section
      className="surface investigation-panel"
      aria-label="Finding summary"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="detail-stack">
          <h2 className="text-xl font-semibold">
            {current ? "Confirmed rule violation" : "Historical rule violation"}
          </h2>
          <p className="text-muted">
            Checked{" "}
            <time dateTime={finding.checked_at}>
              {new Date(finding.checked_at).toLocaleString()}
            </time>
          </p>
        </div>
        {finding.has_comparison && (
          <Link
            className="button primary"
            to="/workbench"
            search={{ view: "verification", finding: selection }}
          >
            View comparison
          </Link>
        )}
      </div>
      {finding.subject_kind === "mutation" && <FindingWrite detail={detail} />}
      <FindingExplanation detail={detail} />
      <section className="detail-stack">
        <h3>What was checked</h3>
        <p className="font-medium">{ruleLabel(finding.rule_name)}</p>
        <ApprovedRule rule={finding.rule} />
      </section>
      <div className="flex flex-wrap gap-x-5 gap-y-2">
        <Link
          className="evidence-link"
          to="/workbench"
          search={{ view: "evidence", finding: selection }}
        >
          See the evidence
        </Link>
        <EvidenceLink reference={{ kind: "check", id: finding.check_id }}>
          Open check result
        </EvidenceLink>
      </div>
    </section>
  );
}
