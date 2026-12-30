//! Exact Finding revisions, approved evidence and published comparisons.

use axum::extract::{Path, Query, State};
use axum::routing::get;
use axum::{Json, Router};
use memscope_core::{Error, Journal};
use memscope_protocol::evidence::EventRef;
use memscope_protocol::experiment::FindingExperiments;
use memscope_protocol::finding::{
    FindingDetail, FindingEvidence, FindingInbox, FindingMemoryUse, FindingPage, FindingRef,
};
use memscope_protocol::investigation::InvestigationPreview;
use memscope_protocol::investigation::proposal::AnalystProposal;
use serde::Deserialize;

use super::{ApiError, Bearer};

/// Mount findings reads under the common browser and Journal policy.
pub(super) fn routes() -> Router<Journal> {
    Router::new()
        .route("/findings", get(findings))
        .route("/findings/inbox", get(finding_page))
        .route("/findings/{id}/{revision}", get(finding))
        .route("/findings/{id}/{revision}/evidence", get(finding_evidence))
        .route(
            "/findings/{id}/{revision}/investigation",
            get(investigation),
        )
        .route("/findings/{id}/{revision}/proposal", get(proposal))
        .route(
            "/findings/{id}/{revision}/memory-use",
            get(finding_memory_use),
        )
        .route(
            "/findings/{id}/{revision}/experiments",
            get(finding_experiments),
        )
}

/// Page the Workbench check exceptions without granting any action rights.
async fn finding_page(
    State(journal): State<Journal>,
    bearer: Bearer,
    Query(query): Query<FindingPageQuery>,
) -> Result<Json<FindingPage>, ApiError> {
    Ok(Json(
        journal
            .finding_page(bearer.token(), query.after.as_deref())
            .await?,
    ))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct FindingPageQuery {
    after: Option<String>,
}

/// List public violations through the same current authority as CheckResult.
async fn findings(
    State(journal): State<Journal>,
    bearer: Bearer,
    Query(subject): Query<FindingFilter>,
) -> Result<Json<FindingInbox>, ApiError> {
    let token = bearer.token();
    let findings = match (subject.source_id, subject.event_id) {
        (Some(source_id), Some(event_id)) => {
            journal
                .findings_for_subject(
                    token,
                    &EventRef {
                        source_id,
                        event_id,
                    },
                )
                .await?
        }
        (None, None) => journal.findings(token).await?,
        _ => return Err(Error::InvalidEvidenceRequest.into()),
    };
    Ok(Json(findings))
}

/// Both identifiers are required to select an observation for exact Finding links.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct FindingFilter {
    source_id: Option<String>,
    event_id: Option<String>,
}

/// Resolve a specific Finding revision without replacing it with a newer check.
async fn finding(
    State(journal): State<Journal>,
    Path(finding): Path<FindingRef>,
    bearer: Bearer,
) -> Result<Json<FindingDetail>, ApiError> {
    Ok(Json(
        journal
            .finding(bearer.token(), &finding.id, &finding.revision)
            .await?,
    ))
}

/// Read the approved review's exact highlights with their original context.
async fn finding_evidence(
    State(journal): State<Journal>,
    Path(finding): Path<FindingRef>,
    bearer: Bearer,
) -> Result<Json<Option<FindingEvidence>>, ApiError> {
    Ok(Json(
        journal
            .finding_evidence(bearer.token(), &finding.id, &finding.revision)
            .await?,
    ))
}

/// Preview the approved initial evidence without starting any investigation.
async fn investigation(
    State(journal): State<Journal>,
    Path(finding): Path<FindingRef>,
    bearer: Bearer,
) -> Result<Json<Option<InvestigationPreview>>, ApiError> {
    Ok(Json(
        journal
            .preview_investigation(bearer.token(), &finding)
            .await?,
    ))
}

/// Resolve the unverified suggestion separately from the independent Finding.
async fn proposal(
    State(journal): State<Journal>,
    Path(finding): Path<FindingRef>,
    bearer: Bearer,
) -> Result<Json<Option<AnalystProposal>>, ApiError> {
    Ok(Json(
        journal
            .investigation_proposal(bearer.token(), &finding)
            .await?,
    ))
}

/// Read the verified model-request link under the Workbench operator's grant.
async fn finding_memory_use(
    State(journal): State<Journal>,
    Path(finding): Path<FindingRef>,
    bearer: Bearer,
) -> Result<Json<Option<FindingMemoryUse>>, ApiError> {
    Ok(Json(
        journal
            .finding_memory_use(bearer.token(), &finding.id, &finding.revision)
            .await?,
    ))
}

/// List only explicitly published comparisons under an exact authorized Finding.
async fn finding_experiments(
    State(journal): State<Journal>,
    Path(finding): Path<FindingRef>,
    bearer: Bearer,
) -> Result<Json<FindingExperiments>, ApiError> {
    Ok(Json(
        journal
            .finding_experiments(bearer.token(), &finding.id, &finding.revision)
            .await?,
    ))
}
