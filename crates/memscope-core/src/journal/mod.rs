//! Journal setup, source grants and admission of observations.

mod capabilities;
mod capture_policy;
pub(super) mod coverage;
mod error;
pub(super) mod ingest;
mod sdk;
pub(super) mod sources;
mod updates;

pub use capabilities::{
    BackendObservation, BackendProfile, RegisteredSources, WorkbenchCapabilities,
};
pub use coverage::{CaptureCompletion, CaptureReconciliation};
pub(crate) use coverage::{decimal_count, reconcile_stream, valid_stream_id};
pub use error::Error;
pub use ingest::Receipt;
pub use sdk::SdkRegistration;
pub use sources::{AuthenticationAuthority, CaptureSource, CaptureSources};

use std::sync::Arc;

use sqlx::{PgPool, postgres::PgPoolOptions};

use self::sources::authorize;

/// Only server startup can install the schema and enroll observation sources.
#[derive(Clone, Copy, PartialEq)]
enum Startup {
    Initialize,
    Existing,
}

/// The local Journal scoped to one Target and execution environment.
#[derive(Clone)]
pub struct Journal {
    /// Shared pool for the Target's event log and read indexes.
    pub(super) pool: PgPool,
    /// Registered grants for the Backend Adapter and Execution Hook.
    pub(super) sources: Arc<CaptureSources>,
    /// Credential of the trusted local Workbench operator.
    pub(super) read_token: String,
    /// Per-instance key that authenticates continuation tokens.
    pub(super) cursor_key: [u8; 32],
    /// A launch-time grant for the Workbench operator. Never set by an API call.
    pub(super) allow_write_review: bool,
    /// Owner-granted authority to decide on a registered, stopped repair target.
    pub(super) allow_repair_decisions: bool,
}

impl Journal {
    /// Verifies the local Workbench credential without accessing storage.
    ///
    /// # Errors
    /// Returns an authorization error for credentials other than the configured operator token.
    pub fn authorize_read(&self, token: &str) -> Result<(), Error> {
        authorize(token, &self.read_token)
    }

    /// Opens the local Journal and registers its two observation sources.
    ///
    /// Validate the source grants, connect to PostgreSQL and apply embedded
    /// migrations before registering the sources. The supplied operator credential
    /// authorizes the local Workbench and Journal queries. Each source
    /// credential authorizes only that source's ingest. Opening an existing
    /// database verifies its identities and evidence grants against configuration.
    ///
    /// # Errors
    /// Rejects invalid credentials or source configuration. Returns
    /// [`Error::SourceMismatch`] for an existing database with different grants.
    /// Reports database connection, storage and migration failures separately.
    pub async fn open(
        url: &str,
        sources: CaptureSources,
        read_token: String,
    ) -> Result<Self, Error> {
        Self::connect(url, sources, read_token, Startup::Initialize).await
    }

    /// Validate an already enrolled deployment without migrations or new registrations.
    /// The trusted Analyst launcher must never initialize an unrelated database.
    ///
    /// # Errors
    /// Fails on a missing schema, mismatched deployment or invalid credentials.
    pub async fn attach(
        url: &str,
        sources: CaptureSources,
        read_token: String,
    ) -> Result<Self, Error> {
        Self::connect(url, sources, read_token, Startup::Existing).await
    }

    /// Share credential and source validation across the two launch paths.
    async fn connect(
        url: &str,
        sources: CaptureSources,
        read_token: String,
        startup: Startup,
    ) -> Result<Self, Error> {
        sources.validate(&read_token)?;
        let pool = PgPoolOptions::new().max_connections(8).connect(url).await?;
        if startup == Startup::Initialize {
            sqlx::migrate!().run(&pool).await?;
        }
        sources.check_deployment(&pool, startup).await?;
        Ok(Self {
            pool,
            sources: Arc::new(sources),
            read_token,
            cursor_key: rand::random(),
            allow_write_review: false,
            allow_repair_decisions: false,
        })
    }

    /// Checks that the Journal can query its storage.
    ///
    /// # Errors
    /// Returns a storage error when PostgreSQL cannot serve the check.
    pub async fn check_storage(&self) -> Result<(), Error> {
        sqlx::query_scalar::<_, i64>("SELECT position FROM journal_cursor")
            .fetch_one(&self.pool)
            .await?;
        Ok(())
    }
}
