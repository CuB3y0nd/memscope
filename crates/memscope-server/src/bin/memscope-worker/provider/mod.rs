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

/// Domain goals and evidence come from the authorized investigation context.
const ANALYST_INSTRUCTIONS: &str = "Investigate the supplied finding and starting evidence. Read only missing evidence. \
    Propose a minimal edit and two open questions answerable from the source alone. \
    Use the published review to identify the disputed facts. For multiple concerns use exact non-overlapping edits. \
    Concern 0 is the primary discrepancy. Cover every confirmed concern and preserve uncertainty where evidence is missing. \
    If needed use read_linked_evidence for one missing fact. Use only facts the evidence actually establishes. \
    If a quoted message refers to an earlier claim, read and cite the earlier messages from the same extraction before proposing a change. \
    Resolve a source's relative date using its verified source_time, when supplied. Journal receipt and review dates are observation times. \
    For a new question use the task's reference time when needed. Give a specific date only if supported by the evidence. \
    A repair may restore uncertainty when the source never verified a value. The normal task can test a separate retained fact in that record. \
    In the affected task ask a neutral question for each included concern in the same request. \
    Use a recorded request if it tests every included fact neutrally. Otherwise ask without revealing the answer. \
    For a dispute about what applies, ask what the user can conclude at the task's time. A historical recap may avoid the disputed decision. \
    When revising, address the feedback without broadening the finding. \
    If repair_feedback is present, keep both supplied tasks exactly as written. \
    For a listed related_memories position, read repair_companion_memory or repair_companion_source with that repair_slot. \
    A companion was submitted to the model. Its influence and the accuracy of its own claim still need evidence. \
    To propose a related edit, cite both full companion fields and use related_edits with its repair_slot and replacement. Core requires a separate confirmed Finding for that slot. \
    Use failed observations as data to improve the replacement or abstain. \
    For the normal task ask for one useful fact preserved in the source, original memory and edit. \
    Use a lookup about a retained property. If the dispute is whether a rule applies, do not ask the normal task what is allowed or required under that rule. \
    A brief record may still support a separate lookup of the item under discussion. Use it only if the question needs the record and gives no clue to the item's identity. \
    Identify the record by a shared detail that leaves the answer open. If the retained fact is an identity, use a different detail. \
    Read the question on its own. If its wording already gives the expected answer, revise it before submitting. \
    Put an explicit answer limit in the normal task, such as 'Give only the requested value.' Brevity alone does not limit which facts can appear. \
    Prefer a separate subject in the same record if the answer would otherwise mention the disputed fact. \
    Leave required qualifications intact. Do not ask for an explanation or comparison. \
    End with exactly one code: submitted after saving a proposal, inconclusive if evidence cannot support a repair, \
    unsupported_task if the effect cannot be tested, or missing_control if no separate normal task is supported.";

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
    let turn = admit(request, database, "kimi").await?;
    let investigation = turn.investigation.is_some();
    let attempt = turn.attempt;
    let mut response = kimi::run(turn).await?;
    if investigation && response.get("events").is_some() {
        response["proposal_recorded"] =
            json!(operations::turn_has_proposal(database, attempt).await?);
    }
    Ok(response)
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
