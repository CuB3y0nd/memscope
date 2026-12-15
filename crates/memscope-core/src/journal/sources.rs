//! Registration and ingest grants for the local Target's observation sources.

use memscope_protocol::{Observation, ObservationEvent, TaskAuthentication};
use serde::{Deserialize, Serialize};
use sqlx::PgPool;
use subtle::ConstantTimeEq;

use crate::{BackendProfile, Error, Journal, NativeWriteScope};

impl Journal {
    /// Confirm that an SDK reached the Journal with its own source grant.
    ///
    /// This updates onboarding state without reserving an observation position.
    ///
    /// # Errors
    /// Rejects a credential that cannot report for the requested source.
    /// Returns a storage error if the confirmation cannot be saved.
    pub async fn confirm_sdk_connection(&self, token: &str, source: &str) -> Result<(), Error> {
        let (_, authorized) = self.sources.ingest(token)?;
        if source != authorized {
            return Err(Error::Unauthorized);
        }
        sqlx::query(
            "UPDATE journal_sources SET connection_confirmed = true
               WHERE source_id = $1 AND NOT connection_confirmed",
        )
        .bind(source)
        .execute(&self.pool)
        .await?;
        Ok(())
    }
}

/// A source identity and the credential issued to its producer.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CaptureSource {
    /// Stable registered identity used in evidence references.
    pub id: String,
    /// Bearer credential for this source's ingest grant.
    pub ingest_token: String,
}

/// The two source grants within one local Target and execution environment.
pub struct CaptureSources {
    /// Source authorized to report native writes and recalls.
    pub backend: CaptureSource,
    /// Source authorized to report task entry, model context, and task outcomes.
    pub execution: CaptureSource,
    /// Optional deployment qualification for this backend adapter.
    pub backend_profile: Option<BackendProfile>,
    /// Optional isolated scope authorized to supply native write positions.
    pub native_write_scope: Option<NativeWriteScope>,
    /// Optional grant for the Execution Hook to report authentication at task entry.
    pub execution_authentication: Option<AuthenticationAuthority>,
    /// Deployment qualification for a single decision invocation and exhaustive
    /// memory mapping at the actual client boundary of the admitted workload.
    pub complete_context_mapping: bool,
}

/// Deployment-approved authentication boundary for the registered Execution Hook.
///
/// The issuer and method must match the evidence captured at task entry. This
/// grant concerns business identity evidence and carries no Journal read or
/// native modification rights.
#[derive(Clone, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AuthenticationAuthority {
    /// Target identity issuer approved for this source.
    pub issuer: String,
    /// Authentication method verified at the Target boundary.
    pub method: String,
}

impl AuthenticationAuthority {
    /// Require bounded identifiers before persisting the source grant.
    fn valid(&self) -> bool {
        [&self.issuer, &self.method].into_iter().all(|value| {
            (1..=128).contains(&value.len()) && value.bytes().all(|b| b.is_ascii_graphic())
        })
    }

    /// Compare both dimensions of the approved authentication boundary.
    fn covers(&self, evidence: &TaskAuthentication) -> bool {
        self.issuer == evidence.principal.issuer && self.method == evidence.method
    }
}

/// Registered source role used to check ingest permissions.
#[derive(Clone, Copy)]
pub(crate) enum SourceKind {
    /// Backend Adapter reporting native memory activity.
    Backend,
    /// Execution Hook reporting task and model activity.
    Execution,
}

impl SourceKind {
    /// Check which event types the role may submit through live ingest.
    pub(crate) fn allows(self, observation: &ObservationEvent) -> bool {
        match observation {
            ObservationEvent::Operation { name, .. } => match name {
                memscope_protocol::OperationName::Extract
                | memscope_protocol::OperationName::Memory => matches!(self, Self::Backend),
                memscope_protocol::OperationName::Tool => matches!(self, Self::Execution),
            },
            ObservationEvent::Mutation { .. } | ObservationEvent::Retrieval { .. } => {
                matches!(self, Self::Backend)
            }
            ObservationEvent::TaskStarted { .. }
            | ObservationEvent::ContextUse { .. }
            | ObservationEvent::TaskResult { .. } => matches!(self, Self::Execution),
            ObservationEvent::StateObserved { .. } => false,
        }
    }
}

/// Check the source identifier's allowed ASCII characters and length.
pub(crate) fn valid_source_id(id: &str) -> bool {
    (1..=128).contains(&id.len())
        && id
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'-' | b'_'))
}

/// Compare bearer credentials using a constant-time equality check.
pub(crate) fn authorize(provided: &str, expected: &str) -> Result<(), Error> {
    if provided.as_bytes().ct_eq(expected.as_bytes()).into() {
        Ok(())
    } else {
        Err(Error::Unauthorized)
    }
}

impl CaptureSources {
    /// Accept authentication evidence only from the authorized task entry.
    pub(crate) fn allows_authentication(&self, observation: &Observation) -> bool {
        observation.authentication.as_ref().is_none_or(|evidence| {
            matches!(observation.payload, ObservationEvent::TaskStarted { .. })
                && self
                    .execution_authentication
                    .as_ref()
                    .is_some_and(|authority| authority.covers(evidence))
        })
    }

    /// Admit native write evidence only within the registered isolated scope.
    pub(crate) fn allows_write_scope(&self, observation: &ObservationEvent) -> bool {
        match observation {
            ObservationEvent::Mutation {
                native_write: Some(evidence),
                ..
            } => self
                .native_write_scope
                .as_ref()
                .is_some_and(|scope| scope.covers(evidence)),
            _ => true,
        }
    }

    /// Require distinct valid identities and distinct ingest and read credentials.
    pub(crate) fn validate(&self, read_token: &str) -> Result<(), Error> {
        if self.backend.id == self.execution.id
            || !valid_source_id(&self.backend.id)
            || !valid_source_id(&self.execution.id)
            || self
                .backend_profile
                .as_ref()
                .is_some_and(|profile| !profile.valid())
            || self
                .native_write_scope
                .as_ref()
                .is_some_and(|scope| !scope.valid())
            || self
                .execution_authentication
                .as_ref()
                .is_some_and(|authority| !authority.valid())
        {
            return Err(Error::InvalidSource);
        }
        let backend = &self.backend.ingest_token;
        let execution = &self.execution.ingest_token;
        if backend == execution
            || [backend.as_str(), execution.as_str(), read_token]
                .into_iter()
                .any(|token| token.len() < 24 || token.bytes().any(|byte| !byte.is_ascii_graphic()))
            || backend == read_token
            || execution == read_token
        {
            return Err(Error::Unauthorized);
        }
        Ok(())
    }

    /// Bind a Journal to the configured source pair and reject a different pair on reopen.
    pub(crate) async fn register(&self, pool: &PgPool) -> Result<(), Error> {
        let mut transaction = pool.begin().await?;
        let native_scope = self
            .native_write_scope
            .as_ref()
            .map(|scope| scope.native_scope.as_str());
        let scope_lifecycle = self
            .native_write_scope
            .as_ref()
            .map(|scope| scope.scope_lifecycle.as_str());
        let authority = self.execution_authentication.as_ref();
        let issuer = authority.map(|authority| authority.issuer.as_str());
        let method = authority.map(|authority| authority.method.as_str());
        sqlx::query(
            "INSERT INTO journal_sources (kind, source_id, native_write_scope, native_write_lifecycle,
                                          authentication_issuer, authentication_method, backend_profile,
                                          complete_context_mapping)
             VALUES ('backend', $1, $3, $4, NULL, NULL, $7, false),
                    ('execution', $2, NULL, NULL, $5, $6, NULL, $8)
             ON CONFLICT DO NOTHING",
        )
        .bind(&self.backend.id)
        .bind(&self.execution.id)
        .bind(native_scope)
        .bind(scope_lifecycle)
        .bind(issuer)
        .bind(method)
        .bind(self.backend_profile.as_ref().map(sqlx::types::Json))
        .bind(self.complete_context_mapping)
        .execute(&mut *transaction)
        .await?;
        let matches: bool = sqlx::query_scalar(
            "SELECT count(*) = 2 FROM journal_sources
              WHERE (kind = 'backend' AND source_id = $1
                     AND native_write_scope IS NOT DISTINCT FROM $3
                     AND native_write_lifecycle IS NOT DISTINCT FROM $4
                     AND backend_profile IS NOT DISTINCT FROM $7)
                 OR (kind = 'execution' AND source_id = $2
                     AND authentication_issuer IS NOT DISTINCT FROM $5
                     AND authentication_method IS NOT DISTINCT FROM $6
                     AND complete_context_mapping = $8)",
        )
        .bind(&self.backend.id)
        .bind(&self.execution.id)
        .bind(native_scope)
        .bind(scope_lifecycle)
        .bind(issuer)
        .bind(method)
        .bind(self.backend_profile.as_ref().map(sqlx::types::Json))
        .bind(self.complete_context_mapping)
        .fetch_one(&mut *transaction)
        .await?;
        if !matches {
            return Err(Error::SourceMismatch);
        }
        transaction.commit().await?;
        Ok(())
    }

    /// Resolve an ingest credential to its registered role and source identity.
    pub(crate) fn ingest(&self, token: &str) -> Result<(SourceKind, &str), Error> {
        let backend = authorize(token, &self.backend.ingest_token).is_ok();
        let execution = authorize(token, &self.execution.ingest_token).is_ok();
        match (backend, execution) {
            (true, false) => Ok((SourceKind::Backend, &self.backend.id)),
            (false, true) => Ok((SourceKind::Execution, &self.execution.id)),
            _ => Err(Error::Unauthorized),
        }
    }
}
