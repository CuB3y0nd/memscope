//! Shared admission inputs and configured model discovery for isolated providers.

mod codex;
mod kimi;
mod relay;

use std::env;
use std::io;
use std::path::Path;
use std::time::Duration;

use memscope_core::operations;
use memscope_protocol::operations::ModelProfile;
use memscope_server::InvestigationMcp;
use serde::Deserialize;
use serde_json::{Value, json};
use uuid::Uuid;

use super::Failure;

/// The Journal resolves the role, provider, model and evidence from the reservation.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Request {
    attempt: Uuid,
    review: Option<Review>,
}

/// Trusted evaluator instructions and evidence for a tool-free judgment.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Review {
    instructions: String,
    input: String,
    schema: Value,
}

struct Turn {
    attempt: Uuid,
    profile: ModelProfile,
    deadline: Duration,
    review: Option<Review>,
    investigation: Option<InvestigationMcp>,
}

/// Dispatch one authorized Codex turn.
pub(super) async fn run_codex(request: Request, database: &str) -> Result<Value, Failure> {
    codex::run(admit(request, database, "codex").await?).await
}

/// Dispatch one authorized Kimi turn.
pub(super) async fn run_kimi(request: Request, database: &str) -> Result<Value, Failure> {
    kimi::run(admit(request, database, "kimi").await?).await
}

/// Consume one reservation and open its exact evidence scope on the host.
async fn admit(request: Request, database: &str, provider: &str) -> Result<Turn, Failure> {
    let grant = operations::take_turn(database, request.attempt, provider).await?;
    if grant.investigation.is_some() == request.review.is_some() {
        return Err("work does not match the reserved role".into());
    }
    if !grant.profile.valid() || !(1..=900).contains(&grant.seconds) {
        return Err("invalid model profile or deadline".into());
    }
    let investigation = if let Some(grant) = grant.investigation {
        let native = env::var_os("MEMSCOPE_NATIVE_REGISTRATION");
        Some(
            InvestigationMcp::open(
                grant.finding,
                grant.round,
                Path::new("memscope-capture.json"),
                native.as_deref().map(Path::new),
            )
            .await
            .map_err(io::Error::other)?,
        )
    } else {
        None
    };
    Ok(Turn {
        attempt: request.attempt,
        profile: grant.profile,
        deadline: Duration::from_secs(u64::from(grant.seconds)),
        review: request.review,
        investigation,
    })
}

/// Advertise models only for providers configured by the local launcher.
pub(super) async fn refresh(database: &str) -> Result<Value, Failure> {
    let mut models = if env::var_os("MEMSCOPE_KIMI_IMAGE").is_some() {
        kimi::catalog()
    } else {
        Vec::new()
    };
    if env::var_os("MEMSCOPE_ANALYST_IMAGE").is_some()
        && let Ok(codex) = codex::catalog().await
    {
        models.extend(codex);
    }
    operations::store_models(database, &models).await?;
    Ok(json!({"count":models.len()}))
}
