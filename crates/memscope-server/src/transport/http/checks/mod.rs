//! Workbench check requests delegate authorization and admission to Core.

use axum::extract::Path;
use axum::http::StatusCode;
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use memscope_core::checks::CheckError;
use memscope_core::{
    Journal,
    experiments::{ExperimentError, context},
};
use memscope_protocol::check::{
    CheckApproval, CheckExplanation, CheckPreparation, CheckRef, CheckRegistration,
    ImportReference, ImportedReference, PrepareCheck, RunCheck,
};
use memscope_protocol::context_repair::{ContextRepairDecision, ContextRepairList};
use memscope_protocol::experiment::{ExperimentRef, RepairDecision};
use memscope_protocol::finding::FindingRef;
use memscope_protocol::investigation::InvestigationPreview;

mod operator;
use operator::{Checks, Operator};

use super::ApiError;
use super::session::BrowserAccess;

/// Mount the read-only prepare and explicit register operations.
pub(super) fn router(journal: Journal, access: BrowserAccess) -> Router {
    Router::new()
        .route("/experiments/{id}/{revision}/decision", post(decide_repair))
        .route(
            "/findings/{id}/{revision}/context-repairs",
            get(context_repairs),
        )
        .route(
            "/findings/{id}/{revision}/context-repairs/decision",
            post(decide_context_repair),
        )
        .route("/operations/budget", post(set_budget))
        .route("/checks/approvals", get(approvals).post(approve))
        .route("/checks/approvals/{id}/{revision}", get(check_explanation))
        .route("/checks/templates", get(templates))
        .route("/checks/sources", get(sources))
        .route("/checks/preview", post(preview))
        .route("/checks/approvals/revoke", post(revoke))
        .route("/checks/inputs", post(import_reference))
        .route("/checks/prepare", post(prepare))
        .route("/checks/reviews/{job_id}", post(review_write))
        .route(
            "/findings/{id}/{revision}/investigation",
            post(prepare_investigation),
        )
        .route("/checks", post(run))
        .with_state(Checks { journal, access })
}

/// Update local limits without authorizing model dispatch or publishing private work.
async fn set_budget(
    operator: Operator,
    Json(request): Json<memscope_protocol::operations::ReviewBudget>,
) -> Result<Json<memscope_protocol::operations::Operations>, ApiError> {
    Ok(Json(
        operator
            .journal
            .set_budget(operator.token(), request)
            .await?,
    ))
}

/// Read the operator-facing starting points for authoring a check.
async fn templates(
    operator: Operator,
) -> Result<Json<Vec<memscope_protocol::check::CheckTemplate>>, HttpCheckError> {
    Ok(Json(operator.journal.check_templates(operator.token())?))
}

/// Return sources this operator can bind to registered checks.
async fn sources(
    operator: Operator,
) -> Result<Json<Vec<memscope_protocol::check::BindingSource>>, HttpCheckError> {
    Ok(Json(
        operator.journal.check_sources(operator.token()).await?,
    ))
}

/// Preview an authorized observation without approving settings or dispatching a model.
async fn preview(
    operator: Operator,
    Json(request): Json<memscope_protocol::check::PreviewCheck>,
) -> Result<Json<memscope_protocol::check::CheckPreview>, HttpCheckError> {
    let result = operator
        .journal
        .preview_check(operator.token(), &request.approval, &request.subject)
        .await?;
    Ok(Json(result))
}

/// Activate a verified observation profile with the operator's check settings.
async fn approve(
    operator: Operator,
    Json(request): Json<memscope_protocol::check::ApproveRegisteredCheck>,
) -> Result<(StatusCode, Json<CheckRef>), HttpCheckError> {
    let approval = operator
        .journal
        .approve_registered_check(operator.token(), request)
        .await?;
    operator.updates.notify();
    Ok((StatusCode::CREATED, Json(approval)))
}

/// Record the local operator's explicit request to prepare an investigation.
async fn prepare_investigation(
    operator: Operator,
    Path(finding): Path<FindingRef>,
    Json(request): Json<memscope_protocol::investigation::InvestigationPreparation>,
) -> Result<Json<InvestigationPreview>, ApiError> {
    let result = operator
        .journal
        .prepare_investigation(operator.token(), &finding, &request)
        .await?;
    operator.updates.notify();
    Ok(Json(result))
}

/// Freeze independent data through the same authority and content ownership approvals.
async fn import_reference(
    operator: Operator,
    Json(request): Json<ImportReference>,
) -> Result<(StatusCode, Json<ImportedReference>), HttpCheckError> {
    let reference = operator
        .journal
        .import_reference(operator.token(), request)
        .await?;
    Ok((StatusCode::ACCEPTED, Json(reference)))
}

/// A session-bound decision carries only the selected target and choice.
async fn decide_repair(
    operator: Operator,
    Path(reference): Path<ExperimentRef>,
    Json(decision): Json<RepairDecision>,
) -> Result<Json<ExperimentRef>, HttpCheckError> {
    if !operator.browser {
        return Err(HttpCheckError(StatusCode::FORBIDDEN, "browser_required"));
    }
    operator
        .journal
        .decide_repair(operator.token(), &reference, decision)
        .await
        .map_err(|error| match error {
            ExperimentError::Capture(memscope_core::Error::Unauthorized) => {
                HttpCheckError(StatusCode::FORBIDDEN, "decision_forbidden")
            }
            ExperimentError::Conflict | ExperimentError::NotFound | ExperimentError::Capture(_) => {
                HttpCheckError(StatusCode::CONFLICT, "offer_unavailable")
            }
            _ => HttpCheckError(StatusCode::SERVICE_UNAVAILABLE, "decision_unavailable"),
        })?;
    operator.updates.notify();
    Ok(Json(reference))
}

/// Read the persisted context experiments attached to this Finding.
async fn context_repairs(
    operator: Operator,
    Path(finding): Path<FindingRef>,
) -> Result<Json<ContextRepairList>, HttpCheckError> {
    Ok(Json(
        context::list(&operator.journal, operator.token(), &finding).await?,
    ))
}

/// Apply one browser decision to an isolated recall experiment.
async fn decide_context_repair(
    operator: Operator,
    Path(finding): Path<FindingRef>,
    Json(decision): Json<ContextRepairDecision>,
) -> Result<Json<ContextRepairList>, HttpCheckError> {
    if !operator.browser {
        return Err(HttpCheckError(StatusCode::FORBIDDEN, "browser_required"));
    }
    context::decide(&operator.journal, operator.token(), &finding, decision).await?;
    operator.updates.notify();
    Ok(Json(
        context::list(&operator.journal, operator.token(), &finding).await?,
    ))
}

/// Serializable authorization and request failure without evidence contents.
pub(super) struct HttpCheckError(StatusCode, &'static str);

impl From<ExperimentError> for HttpCheckError {
    /// Map context experiment denials and conflicts to stable operator responses.
    fn from(error: ExperimentError) -> Self {
        match error {
            ExperimentError::Capture(memscope_core::Error::Unauthorized) => {
                Self(StatusCode::FORBIDDEN, "decision_forbidden")
            }
            ExperimentError::Invalid(_) | ExperimentError::Conflict | ExperimentError::NotFound => {
                Self(StatusCode::CONFLICT, "offer_unavailable")
            }
            _ => Self(StatusCode::SERVICE_UNAVAILABLE, "decision_unavailable"),
        }
    }
}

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

/// List ready visible bindings for selecting a check.
async fn approvals(operator: Operator) -> Result<Json<Vec<CheckApproval>>, HttpCheckError> {
    Ok(Json(
        operator.journal.check_approvals(operator.token()).await?,
    ))
}

/// Explain one approved revision using the same read authority as the check list.
async fn check_explanation(
    operator: Operator,
    Path(check): Path<CheckRef>,
) -> Result<Json<CheckExplanation>, HttpCheckError> {
    Ok(Json(
        operator
            .journal
            .check_explanation(operator.token(), &check)
            .await?,
    ))
}

/// Confirm a frozen write review under the launch-time operator grant.
async fn review_write(
    operator: Operator,
    Path(job_id): Path<String>,
    Json(proof): Json<memscope_protocol::check::review::VerifiedCheck>,
) -> Result<Json<memscope_protocol::check::CheckResult>, HttpCheckError> {
    let result = operator
        .journal
        .review_write(operator.token(), &job_id, proof)
        .await?;
    operator.updates.notify();
    Ok(Json(result))
}

/// Resolve actual preparation without registering a check.
async fn prepare(
    operator: Operator,
    Json(request): Json<PrepareCheck>,
) -> Result<Json<CheckPreparation>, HttpCheckError> {
    Ok(Json(
        operator
            .journal
            .prepare_check(operator.token(), request)
            .await?,
    ))
}

/// Register an authorized check and optional independent reference atomically.
async fn run(
    operator: Operator,
    Json(request): Json<RunCheck>,
) -> Result<(StatusCode, Json<CheckRegistration>), HttpCheckError> {
    let result = operator
        .journal
        .run_check(operator.token(), request)
        .await?;
    Ok((StatusCode::ACCEPTED, Json(result)))
}

/// Stop registering new work against this approval without losing its history.
async fn revoke(
    operator: Operator,
    Json(check): Json<CheckRef>,
) -> Result<Json<CheckRef>, HttpCheckError> {
    operator
        .journal
        .revoke_public_check(operator.token(), &check)
        .await?;
    operator.updates.notify();
    Ok(Json(check))
}
