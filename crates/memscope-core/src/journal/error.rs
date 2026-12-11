//! Shared errors for authorized Journal operations.

/// Errors a transport can report without exposing database internals.
#[derive(Debug, thiserror::Error)]
pub enum Error {
    /// Credentials do not grant the requested operation.
    #[error("unauthorized")]
    Unauthorized,
    /// The configured observation source is invalid.
    #[error("invalid observation source")]
    InvalidSource,
    /// This local preview database is already bound to different source grants.
    #[error("observation sources do not match the local Journal")]
    SourceMismatch,
    /// An observation is invalid or exceeds this interface's declared bounds.
    #[error("invalid observation batch")]
    InvalidBatch,
    /// An event identity or task binding conflicts with stored evidence.
    #[error("event identity or task binding already has different evidence")]
    Conflict,
    /// The requested page size exceeds the supported range.
    #[error("invalid page size")]
    InvalidPageSize,
    /// The page query parameters could not be decoded.
    #[error("invalid page query")]
    InvalidPageQuery,
    /// The memory search query is missing, empty, or exceeds its character limit.
    #[error("invalid memory search query")]
    InvalidSearchQuery,
    /// The selected section, byte budget, or cutoff is invalid for this read.
    #[error("invalid evidence request")]
    InvalidEvidenceRequest,
    /// The requested recorded chunk cannot fit in the supplied byte budget.
    #[error("content budget exceeded")]
    ContentBudgetExceeded,
    /// The Journal did not complete the search within its database deadline.
    #[error("search timed out")]
    SearchTimedOut,
    /// The continuation is unavailable, altered, or belongs to another query.
    #[error("invalid page cursor")]
    InvalidCursor,
    /// The requested observation is unavailable in this source.
    #[error("not found")]
    NotFound,
    /// Storage could not complete the operation.
    #[error("journal unavailable")]
    Storage(#[from] sqlx::Error),
    /// The Journal schema could not be brought up to date.
    #[error("journal migration failed")]
    Migration(#[from] sqlx::migrate::MigrateError),
    /// Stored evidence could not be decoded.
    #[error("invalid journal data")]
    Json(#[from] serde_json::Error),
}
