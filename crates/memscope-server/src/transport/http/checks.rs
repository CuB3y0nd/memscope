//! Workbench check requests delegate authorization and admission to Core.

use axum::extract::{Path, State};
use axum::http::{HeaderMap, StatusCode};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use memscope_core::Journal;
use memscope_core::checks::CheckError;
use memscope_protocol::check::{
    CheckApproval, CheckExplanation, CheckPreparation, CheckRef, CheckRegistration,
    ImportReference, ImportedReference, PrepareCheck, RunCheck,
};
use memscope_protocol::finding::FindingRef;

use super::ApiError;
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
        .route("/operations/budget", post(set_budget))
        .route("/checks/approvals", get(approvals).post(approve))
        .route("/checks/approvals/{id}/{revision}", get(check_explanation))
        .route("/checks/templates", get(templates))
        .route("/checks/sources", get(sources))
        .route("/checks/preview", post(preview))
        .route("/checks/approvals/revoke", post(revoke))
        .route("/checks/inputs", post(import_reference))
        .route("/checks/prepare", post(prepare))
        .route(
            "/findings/{id}/{revision}/investigation",
            post(prepare_investigation),
        )
        .route("/checks", post(run))
        .with_state(Checks { journal, access })
}

/// Update local limits without authorizing model dispatch or publishing private work.
async fn set_budget(
    State(api): State<Checks>,
    headers: HeaderMap,
    Json(request): Json<memscope_protocol::operations::ReviewBudget>,
) -> Response {
    let token = match workbench_token(&api.access, &headers, true) {
        Ok(token) => token,
        Err(err) => return err.into_response(),
    };
    match api.journal.set_budget(token, request).await {
        Ok(summary) => Json(summary).into_response(),
        Err(err) => ApiError::from(err).into_response(),
    }
}

/// Read the operator-facing starting points for authoring a check.
async fn templates(
    State(api): State<Checks>,
    headers: HeaderMap,
) -> Result<Json<Vec<memscope_protocol::check::CheckTemplate>>, HttpCheckError> {
    let token = workbench_token(&api.access, &headers, false)?;
    Ok(Json(api.journal.check_templates(token)?))
}

/// Return sources this operator can bind to registered checks.
async fn sources(
    State(api): State<Checks>,
    headers: HeaderMap,
) -> Result<Json<Vec<memscope_protocol::check::BindingSource>>, HttpCheckError> {
    let token = workbench_token(&api.access, &headers, false)?;
    Ok(Json(api.journal.check_sources(token).await?))
}

/// Preview an authorized observation without approving settings or dispatching a model.
async fn preview(
    State(api): State<Checks>,
    headers: HeaderMap,
    Json(request): Json<memscope_protocol::check::PreviewCheck>,
) -> Result<Json<memscope_protocol::check::CheckPreview>, HttpCheckError> {
    let token = workbench_token(&api.access, &headers, true)?;
    let result = api
        .journal
        .preview_check(token, &request.approval, &request.subject)
        .await?;
    Ok(Json(result))
}

/// Activate a verified observation profile with the operator's check settings.
async fn approve(
    State(api): State<Checks>,
    headers: HeaderMap,
    Json(request): Json<memscope_protocol::check::ApproveRegisteredCheck>,
) -> Result<(StatusCode, Json<CheckRef>), HttpCheckError> {
    let token = workbench_token(&api.access, &headers, true)?;
    let approval = api.journal.approve_registered_check(token, request).await?;
    api.access.updates.notify();
    Ok((StatusCode::CREATED, Json(approval)))
}

/// Record the local operator's explicit request to prepare an investigation.
async fn prepare_investigation(
    State(api): State<Checks>,
    Path((id, revision)): Path<(String, String)>,
    headers: HeaderMap,
) -> Response {
    let token = match workbench_token(&api.access, &headers, true) {
        Ok(token) => token,
        Err(error) => return error.into_response(),
    };
    let result = api
        .journal
        .prepare_investigation(token, &FindingRef { id, revision })
        .await;
    if result.is_ok() {
        api.access.updates.notify();
    }
    result.map(Json).map_err(ApiError::from).into_response()
}

/// Freeze independent data through the same authority and content ownership approvals.
async fn import_reference(
    State(api): State<Checks>,
    headers: HeaderMap,
    Json(request): Json<ImportReference>,
) -> Result<(StatusCode, Json<ImportedReference>), HttpCheckError> {
    let token = workbench_token(&api.access, &headers, true)?;
    let reference = api.journal.import_reference(token, request).await?;
    Ok((StatusCode::ACCEPTED, Json(reference)))
}

/// Serializable authorization and request failure without evidence contents.
pub(super) struct HttpCheckError(StatusCode, &'static str);

impl From<CheckError> for HttpCheckError {
    /// Report recoverable conflicts and capability gaps explicitly.
    fn from(error: CheckError) -> Self {
        match error {
            CheckError::Forbidden => Self(StatusCode::FORBIDDEN, "check_forbidden"),
            CheckError::NotFound => Self(StatusCode::NOT_FOUND, "not_found"),
            CheckError::Conflict => Self(StatusCode::CONFLICT, "check_conflict"),
            CheckError::StrongerReferenceRequired => {
                Self(StatusCode::FORBIDDEN, "stronger_reference_required")
            }
            CheckError::Unsupported => Self(
                StatusCode::UNPROCESSABLE_ENTITY,
                "check_capability_unavailable",
            ),
            CheckError::Invalid | CheckError::InvalidJudgment => {
                Self(StatusCode::BAD_REQUEST, "invalid_check")
            }
            _ => Self(StatusCode::SERVICE_UNAVAILABLE, "check_unavailable"),
        }
    }
}

impl IntoResponse for HttpCheckError {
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
) -> Result<&'a str, HttpCheckError> {
    let credential = access.credential(headers, post).map_err(|status| {
        HttpCheckError(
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

/// List ready visible bindings for selecting a check.
async fn approvals(
    State(api): State<Checks>,
    headers: HeaderMap,
) -> Result<Json<Vec<CheckApproval>>, HttpCheckError> {
    let token = workbench_token(&api.access, &headers, false)?;
    Ok(Json(api.journal.check_approvals(token).await?))
}

/// Explain one approved revision using the same read authority as the check list.
async fn check_explanation(
    State(api): State<Checks>,
    Path((id, revision)): Path<(String, String)>,
    headers: HeaderMap,
) -> Result<Json<CheckExplanation>, HttpCheckError> {
    let token = workbench_token(&api.access, &headers, false)?;
    let check = CheckRef { id, revision };
    Ok(Json(api.journal.check_explanation(token, &check).await?))
}

/// Resolve actual preparation without registering a check.
async fn prepare(
    State(api): State<Checks>,
    headers: HeaderMap,
    Json(request): Json<PrepareCheck>,
) -> Result<Json<CheckPreparation>, HttpCheckError> {
    let token = workbench_token(&api.access, &headers, true)?;
    Ok(Json(api.journal.prepare_check(token, request).await?))
}

/// Register an authorized check and optional independent reference atomically.
async fn run(
    State(api): State<Checks>,
    headers: HeaderMap,
    Json(request): Json<RunCheck>,
) -> Result<(StatusCode, Json<CheckRegistration>), HttpCheckError> {
    let token = workbench_token(&api.access, &headers, true)?;
    let result = api.journal.run_check(token, request).await?;
    Ok((StatusCode::ACCEPTED, Json(result)))
}

async fn revoke(
    State(state): State<Checks>,
    headers: HeaderMap,
    Json(check): Json<CheckRef>,
) -> Result<Json<CheckRef>, HttpCheckError> {
    let token = workbench_token(&state.access, &headers, true)?;
    state.journal.revoke_public_check(token, &check).await?;
    state.access.updates.notify();
    Ok(Json(check))
}
