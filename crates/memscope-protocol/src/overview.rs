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
    /// Bounded online usage attributed to MemScope's diagnostic work.
    pub usage: CodexUsage,
    /// Recent, exact uses of currently reviewed versions with Journal timing.
    pub use_timing: Vec<UseTiming>,
}

/// Estimates and confirmed charges are separate sums over the same period.
#[derive(Debug, Serialize, Deserialize)]
pub struct CodexUsage {
    /// Calendar days matching the check chart's window.
    pub days: Vec<UsageDay>,
    /// Investigation turns and their observed usage.
    pub analyst: UsageGroup,
    /// Screening, review, verification and other diagnostic turns.
    pub review: UsageGroup,
    /// Exact sum of the available final Credit estimates.
    pub estimated_credits: String,
    /// Known usage priced at the published reference rates, independent of charges.
    pub reference_usd: Option<String>,
    /// Attempts without sufficient pricing or final token evidence for the USD estimate.
    pub unpriced_usd_attempts: String,
    /// Exact sum of independently attributable final purchased Credits.
    pub charged_credits: String,
}

/// Recorded Codex attempts bucketed by launch or latest receipt day.
#[derive(Debug, Serialize, Deserialize)]
pub struct UsageDay {
    /// Local calendar date.
    pub date: String,
    /// Known final estimates for dedicated Analyst turns.
    pub analyst_credits: String,
    /// Known final estimates for other diagnostic turns.
    pub review_credits: String,
    /// Known USD estimate for dedicated Analyst turns. Null if none can be priced.
    pub analyst_usd: Option<String>,
    /// Known USD estimate for other diagnostic turns. Null if none can be priced.
    pub review_usd: Option<String>,
    /// Attempts lacking a final estimate.
    pub unpriced_attempts: String,
    /// Attempts lacking a final USD reference estimate.
    pub unpriced_usd_attempts: String,
    /// Distinct attempts recorded for this day.
    pub attempts: String,
}

/// Exact observed counts and measured provider duration in one phase group.
#[derive(Debug, Serialize, Deserialize)]
pub struct UsageGroup {
    /// Distinct attempts including pending, cancelled, and failed turns.
    pub attempts: String,
    /// Attempts lacking a final estimate.
    pub unpriced_attempts: String,
    /// Attempts lacking a final attributable purchased Credit charge.
    pub unconfirmed_charges: String,
    /// Attempts whose final input, cache, or output counts are unavailable.
    pub incomplete_tokens: String,
    /// Observed final input tokens, including the cached subset.
    pub input_tokens: String,
    /// Observed final cached input tokens.
    pub cached_input_tokens: String,
    /// Observed final output tokens.
    pub output_tokens: String,
    /// Attempts with a positive, terminal provider elapsed time.
    pub timed_attempts: String,
    /// Median elapsed milliseconds of the timed attempts.
    pub median_elapsed_ms: Option<String>,
}

/// An independently recorded Finding and a qualified later or earlier use.
#[derive(Debug, Serialize, Deserialize)]
pub struct UseTiming {
    /// Immutable public Finding revision.
    pub finding: crate::finding::FindingRef,
    /// Approved short heading, when one was published.
    pub summary: Option<String>,
    /// Related flagged write, for generic heading selection.
    pub subject_kind: String,
    /// Actual submitted model request with its historical read boundary.
    pub evidence: crate::finding::FindingMemoryUse,
    /// Journal receipt minus the decision time, rounded toward zero.
    pub seconds: String,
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
