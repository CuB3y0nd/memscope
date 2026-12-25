//! Workbench operations and cost boundaries, independent of any model provider.

use serde::{Deserialize, Serialize};

/// Local, shared spending preference. This never grants evidence access,
/// network access or an automatic right to start a model.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ReviewBudget {
    /// Compare-and-set revision read from the same Journal.
    pub revision: String,
    /// Permit Credit use only within an independently authorized scope.
    pub allow_credits: bool,
    /// Decimal Credits across this Journal's whole recorded workload.
    pub credit_limit: String,
    /// Maximum completed or attempted calls without a published price. Zero
    /// grants none. This bounds unknown-cost work independently of Credits.
    pub unpriced_call_limit: u32,
    /// Hard local elapsed-time limit per turn, including any cleanup.
    pub deadline_seconds: u32,
    /// Profile for the scoped investigation and proposal.
    pub analyst: ModelProfile,
    /// Profile for screening, independent comparisons, and rechecks.
    pub reviewer: ModelProfile,
}

/// Prospectively selected subscription model and reasoning effort.
#[derive(Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ModelProfile {
    /// Exact supported model alias in the connected account catalog.
    pub model: String,
    /// Named reasoning level written to the usage receipt.
    pub reasoning: String,
}

impl ModelProfile {
    /// Validate the identifiers before checking the connected account's catalog.
    #[must_use]
    pub fn valid(&self) -> bool {
        setting(&self.model) && (self.reasoning.is_empty() || setting(&self.reasoning))
    }

    /// Resolve the transport from a catalog alias, never from receipt text alone.
    #[must_use]
    pub fn provider(&self) -> &'static str {
        if self.model.starts_with("kimi-code/") {
            "kimi"
        } else {
            "codex"
        }
    }
}

/// Latest visible review states for active public approvals.
#[derive(Debug, Deserialize, Serialize)]
pub struct CheckQueue {
    /// Pending independent judgments, including work awaiting a reviewer.
    pub pending: String,
    /// Seconds since the oldest open item, absent for an empty queue.
    pub oldest_seconds: Option<String>,
    /// Active checks whose latest decision cannot yet establish a result.
    pub inconclusive: String,
}

/// A text model exposed by a connected subscription account.
#[derive(Debug, Deserialize, Serialize)]
pub struct AccountModel {
    /// Alias passed to the selected provider when a turn is dispatched.
    pub model: String,
    /// Provider's display label.
    pub label: String,
    /// Reasoning settings in provider order. Empty means no user-selectable effort.
    pub efforts: Vec<String>,
    /// Provider's recommended effort, or an empty string for a model without efforts.
    pub default_effort: String,
}

impl AccountModel {
    /// Check that a catalog row can represent a valid model and effort selection.
    #[must_use]
    pub fn valid(&self) -> bool {
        setting(&self.model)
            && (1..=128).contains(&self.label.len())
            && !self.label.chars().any(char::is_control)
            && self.efforts.len() <= 20
            && self.efforts.iter().all(|effort| setting(effort))
            && (self.efforts.is_empty() && self.default_effort.is_empty()
                || self.efforts.contains(&self.default_effort))
    }

    /// An empty effort is valid only where the provider offers no effort setting.
    #[must_use]
    pub fn supports(&self, profile: &ModelProfile) -> bool {
        self.model == profile.model
            && (self.efforts.contains(&profile.reasoning)
                || self.efforts.is_empty() && profile.reasoning.is_empty())
    }
}

/// Bound identifiers that can be used as provider model aliases and settings.
fn setting(value: &str) -> bool {
    (1..=128).contains(&value.len())
        && value
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || b"._/-".contains(&byte))
}

/// A grouping of attempts in the same phase, on the same provider and model.
/// Counters include failed attempts. Missing observations are reported explicitly.
#[derive(Debug, Deserialize, Serialize)]
pub struct UsageSummary {
    /// Review, investigation, unmodified control, treatment or fresh recheck.
    pub purpose: String,
    /// Local inference or an authenticated Codex subscription.
    pub provider: String,
    /// Actual model named by the executor.
    pub model: String,
    /// Distinct attributable invocations, including retries.
    pub attempts: String,
    /// Failed and cancelled invocations.
    pub failed: String,
    /// Invocations without complete attributable token counts.
    pub incomplete: String,
    /// Observed total input, including cached tokens.
    pub input_tokens: String,
    /// Observed cached subset of the input.
    pub cached_input_tokens: String,
    /// Observed billed output bucket.
    pub output_tokens: String,
    /// Total observed elapsed milliseconds across attempts.
    pub elapsed_ms: String,
    /// Decimal estimate only when all applicable prices and tokens are known.
    pub estimated_credits: Option<String>,
    /// Attributable provider charge, absent when any charge is unconfirmed.
    pub charged_credits: Option<String>,
}

/// Eligibility for the next authorized subscription request. An
/// interrupt does not impose a provider-side spending ceiling.
#[derive(Debug, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum OnlineReview {
    /// Check the account, scope, isolation and operator consent before dispatch.
    ManualOnly,
    /// Estimated mode is limited to checks independently enrolled by the owner.
    Estimated,
    /// Eligible checks are enrolled, but spending is disabled.
    Paused,
    /// Reconcile an earlier charge or missing final counters before spending.
    PendingReceipt,
    /// The total published Credit estimate has reached the configured ceiling.
    LimitReached,
}

/// Account-level availability cannot be inferred from individual turns.
#[derive(Debug, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum IncludedQuota {
    /// No independently confirmed, current account window is available.
    Unknown,
}

/// Administrative summary with no raw content, private results or credentials.
#[derive(Debug, Deserialize, Serialize)]
pub struct Operations {
    /// Current local policy, separate from account-level allowance.
    pub budget: ReviewBudget,
    /// Model choices observed for the connected account, with each model's efforts.
    pub models: Vec<AccountModel>,
    /// Current constraint on online work.
    pub online: OnlineReview,
    /// Status of the subscription allowance for this deployment.
    pub included_quota: IncludedQuota,
    /// Recorded usage grouped by workload and actual model.
    pub usage: Vec<UsageSummary>,
    /// Work visible under the current operator grant.
    pub checks: CheckQueue,
}

/// A direct link to the subject and precise check requiring attention.
/// Pending independent judgments have no public decision yet.
#[derive(Debug, Deserialize, Serialize)]
pub struct ReviewItem {
    /// Exact public check revision.
    pub check: crate::check::CheckRef,
    /// Immutable occurrence, including the authorized source.
    pub subject: crate::evidence::EventRef,
    /// Historical scope of the attempt.
    pub through: crate::evidence::JournalPosition,
    /// Whole seconds since the latest attempt was registered.
    pub age_seconds: String,
    /// Opens the historical gap for an inconclusive decision.
    pub check_id: Option<String>,
}

/// Open work ordered by pending decisions first, then evidence gaps.
#[derive(Debug, Deserialize, Serialize)]
pub struct ReviewQueue {
    /// A bounded page of active work. No reference bodies are loaded.
    pub items: Vec<ReviewItem>,
    /// Additional items remain outside this view.
    pub truncated: bool,
}
