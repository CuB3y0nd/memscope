//! Same-origin rule management routes. Core validates roles and immutable revisions.

use axum::extract::{DefaultBodyLimit, Path, State};
use axum::http::HeaderMap;
use axum::routing::{get, post};
use axum::{Json, Router};
use memscope_core::{Journal, MAX_RULE_SOURCE_BYTES};
use memscope_protocol::{
    ApproveRuleDraft, ManagedRule, RuleDraft, RuleDraftRef, RuleManagement, RuleRef, SaveRuleDraft,
    SourceAnalysis, SourceDocument,
};
use uuid::Uuid;

use super::checks::{CheckError, check_credential, token};
use super::session::BrowserAccess;

/// A bounded JSON envelope allows up to six bytes per escaped source byte.
const SOURCE_REQUEST_BYTES: usize = 6 * MAX_RULE_SOURCE_BYTES + 4096;

#[derive(Clone)]
struct Specifications {
    journal: Journal,
    access: BrowserAccess,
}

/// Mount authorized source diagnostics, drafts, and explicit approval operations.
pub(super) fn router(journal: Journal, access: BrowserAccess) -> Router {
    Router::new()
        .route("/specifications/management", get(management))
        .route("/specifications/check", post(check_source))
        .route("/specifications/format", post(format_source))
        .route("/specifications/drafts", post(save_draft))
        .route("/specifications/drafts/discard", post(discard_draft))
        .route("/specifications/drafts/{id}", get(read_draft))
        .route("/specifications/{id}/{revision}/binding", get(managed_rule))
        .route("/specifications/approve", post(approve))
        .route("/specifications/revoke", post(revoke))
        .layer(DefaultBodyLimit::max(SOURCE_REQUEST_BYTES))
        .with_state(Specifications { journal, access })
}

async fn management(
    State(state): State<Specifications>,
    headers: HeaderMap,
) -> Result<Json<RuleManagement>, CheckError> {
    let credential = check_credential(&state.access, &headers, false)?;
    Ok(Json(
        state.journal.rule_management(token(&credential)).await?,
    ))
}

async fn read_draft(
    State(state): State<Specifications>,
    Path(id): Path<Uuid>,
    headers: HeaderMap,
) -> Result<Json<RuleDraft>, CheckError> {
    let credential = check_credential(&state.access, &headers, false)?;
    Ok(Json(
        state.journal.rule_draft(token(&credential), id).await?,
    ))
}

async fn managed_rule(
    State(state): State<Specifications>,
    Path((id, revision)): Path<(String, String)>,
    headers: HeaderMap,
) -> Result<Json<ManagedRule>, CheckError> {
    let credential = check_credential(&state.access, &headers, false)?;
    Ok(Json(
        state
            .journal
            .managed_rule(token(&credential), &RuleRef { id, revision })
            .await?,
    ))
}

async fn check_source(
    State(state): State<Specifications>,
    headers: HeaderMap,
    Json(document): Json<SourceDocument>,
) -> Result<Json<SourceAnalysis>, CheckError> {
    let credential = check_credential(&state.access, &headers, true)?;
    Ok(Json(state.journal.analyze_rule_source(
        token(&credential),
        &document,
        false,
    )?))
}

async fn format_source(
    State(state): State<Specifications>,
    headers: HeaderMap,
    Json(document): Json<SourceDocument>,
) -> Result<Json<SourceAnalysis>, CheckError> {
    let credential = check_credential(&state.access, &headers, true)?;
    Ok(Json(state.journal.analyze_rule_source(
        token(&credential),
        &document,
        true,
    )?))
}

async fn save_draft(
    State(state): State<Specifications>,
    headers: HeaderMap,
    Json(request): Json<SaveRuleDraft>,
) -> Result<Json<RuleDraft>, CheckError> {
    let credential = check_credential(&state.access, &headers, true)?;
    Ok(Json(
        state
            .journal
            .save_rule_draft(token(&credential), request)
            .await?,
    ))
}

async fn approve(
    State(state): State<Specifications>,
    headers: HeaderMap,
    Json(request): Json<ApproveRuleDraft>,
) -> Result<Json<RuleRef>, CheckError> {
    let credential = check_credential(&state.access, &headers, true)?;
    let approval = state
        .journal
        .approve_rule_draft(token(&credential), request)
        .await?;
    state.access.updates.notify();
    Ok(Json(approval))
}

async fn discard_draft(
    State(state): State<Specifications>,
    headers: HeaderMap,
    Json(draft): Json<RuleDraftRef>,
) -> Result<Json<RuleDraftRef>, CheckError> {
    let credential = check_credential(&state.access, &headers, true)?;
    state
        .journal
        .discard_rule_draft(token(&credential), &draft)
        .await?;
    Ok(Json(draft))
}

async fn revoke(
    State(state): State<Specifications>,
    headers: HeaderMap,
    Json(rule): Json<RuleRef>,
) -> Result<Json<RuleRef>, CheckError> {
    let credential = check_credential(&state.access, &headers, true)?;
    state
        .journal
        .revoke_public_rule(token(&credential), &rule)
        .await?;
    state.access.updates.notify();
    Ok(Json(rule))
}
