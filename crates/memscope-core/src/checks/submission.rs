//! Request identity shared by approval, reference import and check registration.

use serde::Serialize;
use sha2::{Digest, Sha256};
use sqlx::PgConnection;
use uuid::Uuid;

use super::CheckError;
use super::access::CheckActor;

/// Fingerprint the normalized request and its exact serialized field values.
pub(super) fn fingerprint(value: &impl Serialize) -> Result<[u8; 32], CheckError> {
    Ok(Sha256::digest(serde_json::to_vec(value)?).into())
}

/// Serialize retries even when the same request ID names two different checks.
pub(super) async fn lock_submission(
    tx: &mut PgConnection,
    actor: &CheckActor,
    request_id: Uuid,
) -> Result<(), CheckError> {
    sqlx::query("SELECT pg_advisory_xact_lock(hashtextextended($1, 0))")
        .bind(format!("{}:{request_id}", actor.principal))
        .execute(tx)
        .await?;
    Ok(())
}
