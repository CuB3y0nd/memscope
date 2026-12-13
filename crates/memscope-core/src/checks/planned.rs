//! Verify the actual task entry for a reference frozen by its qualified launcher.

use memscope_protocol::{EventRef, RuleInputDataRef, RuleRef};
use serde_json::{Map, Value};
use sha2::{Digest, Sha256};
use sqlx::{FromRow, PgConnection};

use super::access::CheckActor;
use super::administration::{RuleError, valid_text};

/// Use the bounded inline task input that the preview can verify in full.
const MAX_TASK_INPUT_BYTES: usize = 4096;

/// The committed boundary and content identity fixed before the attempt.
#[derive(FromRow)]
struct Plan {
    /// Data was frozen for explicit planned applicability.
    planned: bool,
    /// Canonical object digest supplied by the qualified launcher.
    task_input_digest: Option<Vec<u8>>,
    /// Last committed position at approval.
    planned_through: Option<i64>,
}

/// Fingerprint the prepared session and complete input without selecting application fields.
pub(super) fn input_digest(
    session_id: &str,
    input: &Map<String, Value>,
) -> Result<[u8; 32], RuleError> {
    let bytes = serde_json::to_vec(input)?;
    if !valid_text(session_id, 128) || input.is_empty() || bytes.len() > MAX_TASK_INPUT_BYTES {
        return Err(RuleError::Invalid);
    }
    let mut digest = Sha256::new();
    digest.update(serde_json::to_vec(session_id)?);
    digest.update(bytes);
    Ok(digest.finalize().into())
}

/// Resolve the exact start from the same observed run, session and producer.
///
/// Plans without a qualified entry stay unavailable. The approval is local to
/// one frozen attempt. A second task cannot claim it even if a caller repeats
/// the input. The caller holds the binding lock through the resulting write.
pub(super) async fn matching_start(
    tx: &mut PgConnection,
    actor: &CheckActor,
    rule: &RuleRef,
    subject: &EventRef,
    through: i64,
    data: &RuleInputDataRef,
) -> Result<Option<String>, RuleError> {
    let plan = sqlx::query_as::<_, Plan>(
        "SELECT planned_slot IS NOT NULL AS planned, task_input_digest, planned_through
         FROM rule_input_data WHERE data_id = $1 AND rule_id = $2",
    )
    .bind(&data.id)
    .bind(&rule.id)
    .fetch_optional(&mut *tx)
    .await?
    .ok_or(RuleError::NotFound)?;
    if !plan.planned {
        return Ok(None);
    }
    let (Some(digest), Some(planned_through)) = (plan.task_input_digest, plan.planned_through)
    else {
        return Err(RuleError::NotFound);
    };
    if !actor.owner {
        return Err(RuleError::Forbidden);
    }
    let (start, session, input) = sqlx::query_as::<_, (String, String, String)>(
        "SELECT start.event_id, start.session_id, start.observation #>> '{payload,input,text}'
         FROM journal_events terminal
         JOIN journal_events start ON start.source_id = terminal.source_id
             AND start.run_id = terminal.run_id AND start.session_id = terminal.session_id
             AND start.producer_id = terminal.producer_id
             AND start.producer_epoch = terminal.producer_epoch
             AND start.producer_sequence < terminal.producer_sequence
         WHERE terminal.source_id = $1 AND terminal.event_id = $2
             AND terminal.position > $3 AND start.position > $3 AND start.position <= $4
             AND start.observation #>> '{payload,kind}' = 'task_started'
             AND start.observation #>> '{payload,input,status}' = 'available'
             AND (start.observation #>> '{payload,input,text}') IS JSON OBJECT WITH UNIQUE KEYS
             AND NOT EXISTS (
                 SELECT 1 FROM journal_events sibling WHERE sibling.source_id = start.source_id
                   AND sibling.session_id = start.session_id AND sibling.run_id <> start.run_id
                   AND sibling.position <= $4
                   AND sibling.observation #>> '{payload,kind}' = 'task_started'
             )
             AND NOT EXISTS (
                 SELECT 1 FROM rule_inputs i WHERE i.data_id = $5
                   AND (i.source_id, i.event_id) <> (terminal.source_id, terminal.event_id)
             )",
    )
    .bind(&subject.source_id)
    .bind(&subject.event_id)
    .bind(planned_through)
    .bind(through)
    .bind(&data.id)
    .fetch_optional(tx)
    .await?
    .ok_or(RuleError::NotFound)?;
    let input: Map<String, Value> =
        serde_json::from_str(&input).map_err(|_| RuleError::NotFound)?;
    if input_digest(&session, &input)
        .map_err(|_| RuleError::NotFound)?
        .as_slice()
        != digest
    {
        return Err(RuleError::NotFound);
    }
    Ok(Some(start))
}
