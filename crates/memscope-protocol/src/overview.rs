//! Authorized Workbench counts and check activity.

use serde::{Deserialize, Serialize};

use crate::check::CheckOutcome;
use crate::experiment::{RepairState, VerificationOutcome};
use crate::finding::FindingInboxEntry;

/// The actionable state now and daily check outcomes over a bounded window.
#[derive(Debug, Serialize)]
pub struct Overview {
    /// Current public Findings without a verified repair on their latest comparison.
    pub open_findings: String,
    /// Open Findings linked to a verified submission of the exact memory version.
    pub used_findings: String,
    /// Open Findings with an actionable offer on their latest comparison.
    pub awaiting_approval: String,
    /// Checks waiting for review under current public approvals.
    pub pending_checks: String,
    /// Age of the oldest waiting check, in whole seconds.
    pub oldest_seconds: Option<String>,
    /// Whether this Journal contains a definite capture gap report.
    pub capture_gaps_reported: bool,
    /// A bounded set of current Findings ordered by an actionable offer, then use.
    pub priority: Vec<PriorityFinding>,
    /// Calendar days in order, including days with zero recorded outcomes.
    pub days: Vec<CheckDay>,
}

/// One actionable or unresolved Finding and its verified signals.
#[derive(Debug, Serialize)]
pub struct PriorityFinding {
    /// The same public projection as the Findings inbox.
    pub entry: FindingInboxEntry,
    /// A qualified model request used the exact reviewed version.
    pub verified_use: bool,
    /// The latest comparison can be reviewed for an application decision.
    pub awaiting_approval: bool,
    /// Workflow status without the full experiment or its approved excerpts.
    pub comparison: Option<ComparisonProgress>,
}

/// The latest comparison's decisions needed for the priority list.
#[derive(Debug, Serialize, Deserialize)]
pub struct ComparisonProgress {
    /// Outcome of the published comparison.
    pub outcome: VerificationOutcome,
    /// Application state when a repair permission has been recorded.
    pub repair: Option<RepairState>,
    /// An authorized repair offer was declined.
    pub declined: bool,
}

/// Counts of recorded public check attempts settled on one calendar day.
#[derive(Debug, Serialize, Deserialize)]
pub struct CheckDay {
    /// Date in the requested time zone, in ISO calendar format.
    pub date: String,
    /// Satisfied checks, as an exact decimal string.
    pub satisfied: String,
    /// Violated checks, as an exact decimal string.
    pub violated: String,
    /// Inconclusive checks, as an exact decimal string.
    pub inconclusive: String,
}

/// A bounded page of evidence linked from one chart day.
#[derive(Debug, Serialize)]
pub struct DailyChecks {
    /// Most recent results first, within the authorized day and chart outcomes.
    pub checks: Vec<DailyCheck>,
    /// The last row's identity, for the next page of the same day.
    pub next: Option<String>,
}

/// A public check result's identity and summary for navigating to the Inspector.
#[derive(Debug, Serialize, Deserialize)]
pub struct DailyCheck {
    /// Exact immutable result identity.
    pub id: String,
    /// Name of the approved check.
    pub name: String,
    /// What the original check inspected.
    pub subject_kind: String,
    /// A short, authorized preview of a retained write, recall or task result.
    pub preview: Option<String>,
    /// Time the result was decided.
    pub checked_at: String,
    /// Independently recorded outcome.
    pub outcome: CheckOutcome,
}
