//! Workbench check requests delegate authorization and admission to Core.

use axum::extract::{Path, State};
use axum::http::{HeaderMap, StatusCode};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use memscope_core::{Journal, RuleError};
use memscope_protocol::{
    CheckPreparation, CheckRegistration, CheckRule, ImportReference, ImportedReference,
    PrepareCheck, RuleExplanation, RuleRef, RunCheck,
};

use super::session::BrowserAccess;

/// Request state for checks made by the local operator.
#[derive(Clone)]
struct Checks {
    /// The one Core responsible for check operations.
    journal: Journal,
    /// Same-origin session authentication.
    access: BrowserAccess,
}

/// Mount the read-only prepare and explicit register operations.
pub(super) fn router(journal: Journal, access: BrowserAccess) -> Router {
    Router::new()
        .route("/checks/approvals", get(rules).post(approve))
        .route("/checks/approvals/{id}/{revision}", get(rule_explanation))
        .route("/checks/templates", get(templates))
        .route("/checks/approvals/revoke", post(revoke))
        .route("/checks/inputs", post(import_reference))
        .route("/checks/prepare", post(prepare))
        .route("/checks", post(run))
        .with_state(Checks { journal, access })
}

/// Read the operator-facing starting points for authoring a check.
async fn templates(
    State(api): State<Checks>,
    headers: HeaderMap,
) -> Result<Json<Vec<memscope_protocol::CheckTemplate>>, CheckError> {
    let token = workbench_token(&api.access, &headers, false)?;
    Ok(Json(api.journal.check_templates(token)?))
}

/// Activate a verified observation profile with the operator's check settings.
async fn approve(
    State(api): State<Checks>,
    headers: HeaderMap,
    Json(request): Json<memscope_protocol::ApproveRegisteredCheck>,
) -> Result<(StatusCode, Json<RuleRef>), CheckError> {
    let token = workbench_token(&api.access, &headers, true)?;
    let approval = api.journal.approve_registered_check(token, request).await?;
    api.access.updates.notify();
    Ok((StatusCode::CREATED, Json(approval)))
}

/// Freeze independent data through the same authority and content ownership rules.
async fn import_reference(
    State(api): State<Checks>,
    headers: HeaderMap,
    Json(request): Json<ImportReference>,
) -> Result<(StatusCode, Json<ImportedReference>), CheckError> {
    let token = workbench_token(&api.access, &headers, true)?;
    let reference = api.journal.import_reference(token, request).await?;
    Ok((StatusCode::ACCEPTED, Json(reference)))
}

/// Serializable authorization and request failure without evidence contents.
pub(super) struct CheckError(StatusCode, &'static str);

impl From<RuleError> for CheckError {
    /// Report recoverable conflicts and capability gaps explicitly.
    fn from(error: RuleError) -> Self {
        match error {
            RuleError::Forbidden => Self(StatusCode::FORBIDDEN, "check_forbidden"),
            RuleError::NotFound => Self(StatusCode::NOT_FOUND, "not_found"),
            RuleError::Conflict => Self(StatusCode::CONFLICT, "check_conflict"),
            RuleError::StrongerReferenceRequired => {
                Self(StatusCode::FORBIDDEN, "stronger_reference_required")
            }
            RuleError::Unsupported => Self(
                StatusCode::UNPROCESSABLE_ENTITY,
                "check_capability_unavailable",
            ),
            RuleError::Source(_) | RuleError::Invalid | RuleError::InvalidJudgment => {
                Self(StatusCode::BAD_REQUEST, "invalid_check")
            }
            _ => Self(StatusCode::SERVICE_UNAVAILABLE, "check_unavailable"),
        }
    }
}

impl IntoResponse for CheckError {
    /// Return stable codes without reflecting supplied evidence or credentials.
    fn into_response(self) -> Response {
        (self.0, Json(serde_json::json!({ "error": self.1 }))).into_response()
    }
}

/// Resolve the operator token from a bearer or a same-origin browser session.
///
/// Browser POSTs require a session CSRF token. Core verifies the resolved bearer.
pub(super) fn workbench_token<'a>(
    access: &'a BrowserAccess,
    headers: &'a HeaderMap,
    post: bool,
) -> Result<&'a str, CheckError> {
    let credential = access.credential(headers, post).map_err(|status| {
        CheckError(
            status,
            if status == StatusCode::UNAUTHORIZED {
                "unauthorized"
            } else {
                "invalid_origin_or_csrf"
            },
        )
    })?;
    Ok(credential
        .to_str()
        .ok()
        .and_then(|value| value.strip_prefix("Bearer "))
        .unwrap_or_default())
}

/// List ready visible bindings for selecting a rule.
async fn rules(
    State(api): State<Checks>,
    headers: HeaderMap,
) -> Result<Json<Vec<CheckRule>>, CheckError> {
    let token = workbench_token(&api.access, &headers, false)?;
    Ok(Json(api.journal.check_rules(token).await?))
}

/// Explain one approved revision using the same read authority as the rule list.
async fn rule_explanation(
    State(api): State<Checks>,
    Path((id, revision)): Path<(String, String)>,
    headers: HeaderMap,
) -> Result<Json<RuleExplanation>, CheckError> {
    let token = workbench_token(&api.access, &headers, false)?;
    let rule = RuleRef { id, revision };
    Ok(Json(api.journal.rule_explanation(token, &rule).await?))
}

/// Resolve actual preparation without registering a check.
async fn prepare(
    State(api): State<Checks>,
    headers: HeaderMap,
    Json(request): Json<PrepareCheck>,
) -> Result<Json<CheckPreparation>, CheckError> {
    let token = workbench_token(&api.access, &headers, true)?;
    Ok(Json(api.journal.prepare_check(token, request).await?))
}

/// Register an authorized check and optional independent reference atomically.
async fn run(
    State(api): State<Checks>,
    headers: HeaderMap,
    Json(request): Json<RunCheck>,
) -> Result<(StatusCode, Json<CheckRegistration>), CheckError> {
    let token = workbench_token(&api.access, &headers, true)?;
    let result = api.journal.run_check(token, request).await?;
    Ok((StatusCode::ACCEPTED, Json(result)))
}

async fn revoke(
    State(state): State<Checks>,
    headers: HeaderMap,
    Json(rule): Json<RuleRef>,
) -> Result<Json<RuleRef>, CheckError> {
    let token = workbench_token(&state.access, &headers, true)?;
    state.journal.revoke_public_rule(token, &rule).await?;
    state.access.updates.notify();
    Ok(Json(rule))
}
