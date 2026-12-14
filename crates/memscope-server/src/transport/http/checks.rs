//! Workbench check requests delegate authorization and admission to Core.

use axum::extract::{Path, State};
use axum::http::{HeaderMap, HeaderValue, StatusCode};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use memscope_core::{Journal, RuleError};
use memscope_protocol::{
    CheckPreparation, CheckRegistration, CheckRule, ImportReference, ImportedReference,
    PrepareCheck, RuleExplanation, RuleRef, RunCheck,
};

use super::session::BrowserAccess;

/// Scoped request state for browser and administrative access.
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
        .route("/specifications", get(rules))
        .route("/specifications/{id}/{revision}", get(rule_explanation))
        .route("/specifications/inputs", post(import_reference))
        .route("/checks/prepare", post(prepare))
        .route("/checks", post(run))
        .with_state(Checks { journal, access })
}

/// Freeze independent data through the same authority and content ownership rules.
async fn import_reference(
    State(api): State<Checks>,
    headers: HeaderMap,
    Json(request): Json<ImportReference>,
) -> Result<(StatusCode, Json<ImportedReference>), CheckError> {
    let credential = credential(&api, &headers, true)?;
    let reference = api
        .journal
        .import_reference(token(&credential), request)
        .await?;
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

/// Retrieve the originating credential before calling a Core operation.
fn credential(api: &Checks, headers: &HeaderMap, post: bool) -> Result<HeaderValue, CheckError> {
    check_credential(&api.access, headers, post)
}

/// Read a bearer or a same-origin, CSRF-protected browser session credential.
pub(super) fn check_credential(
    access: &BrowserAccess,
    headers: &HeaderMap,
    post: bool,
) -> Result<HeaderValue, CheckError> {
    access.check_credential(headers, post).map_err(|status| {
        CheckError(
            status,
            if status == StatusCode::UNAUTHORIZED {
                "unauthorized"
            } else {
                "invalid_origin_or_csrf"
            },
        )
    })
}

/// Convert the credential's transport encoding only. Core verifies its authority.
pub(super) fn token(credential: &HeaderValue) -> &str {
    credential
        .to_str()
        .ok()
        .and_then(|value| value.strip_prefix("Bearer "))
        .unwrap_or_default()
}

/// List ready visible bindings for selecting a rule.
async fn rules(
    State(api): State<Checks>,
    headers: HeaderMap,
) -> Result<Json<Vec<CheckRule>>, CheckError> {
    let credential = credential(&api, &headers, false)?;
    Ok(Json(api.journal.check_rules(token(&credential)).await?))
}

/// Explain one approved revision using the same read authority as the rule list.
async fn rule_explanation(
    State(api): State<Checks>,
    Path((id, revision)): Path<(String, String)>,
    headers: HeaderMap,
) -> Result<Json<RuleExplanation>, CheckError> {
    let credential = credential(&api, &headers, false)?;
    let rule = RuleRef { id, revision };
    Ok(Json(
        api.journal
            .rule_explanation(token(&credential), &rule)
            .await?,
    ))
}

/// Resolve actual preparation without registering a check.
async fn prepare(
    State(api): State<Checks>,
    headers: HeaderMap,
    Json(request): Json<PrepareCheck>,
) -> Result<Json<CheckPreparation>, CheckError> {
    let credential = credential(&api, &headers, true)?;
    Ok(Json(
        api.journal
            .prepare_check(token(&credential), request)
            .await?,
    ))
}

/// Register an authorized check and optional independent reference atomically.
async fn run(
    State(api): State<Checks>,
    headers: HeaderMap,
    Json(request): Json<RunCheck>,
) -> Result<(StatusCode, Json<CheckRegistration>), CheckError> {
    let credential = credential(&api, &headers, true)?;
    let result = api.journal.run_check(token(&credential), request).await?;
    Ok((StatusCode::ACCEPTED, Json(result)))
}
