//! Journal setup, source grants and admission of observations.

mod capabilities;
pub(super) mod coverage;
mod error;
pub(super) mod ingest;
pub(super) mod sources;

pub use capabilities::{BackendObservation, BackendProfile, RegisteredSources};
pub use coverage::{CaptureCompletion, CaptureReconciliation};
pub(crate) use coverage::{decimal_count, reconcile_stream, valid_stream_id};
pub use error::Error;
pub use ingest::Receipt;
pub use sources::{AuthenticationAuthority, CaptureSource, CaptureSources};

use std::sync::Arc;

use sqlx::postgres::PgPoolOptions;

use self::sources::authorize;
use crate::Journal;

impl Journal {
    /// Verifies the local Journal read credential without accessing storage.
    ///
    /// # Errors
    /// Returns an authorization error for credentials without read access.
    pub fn authorize_read(&self, token: &str) -> Result<(), Error> {
        authorize(token, &self.read_token)
    }

    /// Opens the local Journal and registers its two observation sources.
    ///
    /// Validate the source grants, connect to PostgreSQL and apply embedded
    /// migrations before registering the sources. The supplied read credential
    /// authorizes Journal queries. Each source credential authorizes only that
    /// source's ingest role. Opening an existing database verifies that its
    /// registered identities and evidence grants match the supplied configuration.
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
        sources.validate(&read_token)?;
        let pool = PgPoolOptions::new().max_connections(8).connect(url).await?;
        sqlx::migrate!().run(&pool).await?;
        sources.register(&pool).await?;
        Ok(Self {
            pool,
            sources: Arc::new(sources),
            read_token,
            check_access: crate::CheckAccess::default(),
            cursor_key: rand::random(),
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
