//! Verify the actual task entry for a reference frozen by its qualified launcher.

use memscope_protocol::check::{CheckInputDataRef, CheckRef};
use memscope_protocol::evidence::EventRef;
use serde_json::{Map, Value};
use sha2::{Digest, Sha256};
use sqlx::{FromRow, PgConnection, types::Json};

use crate::checks::access::CheckActor;
use crate::checks::administration::{CheckError, valid_text};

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

/// A root task start with the complete input captured at the actual entry.
#[derive(FromRow)]
pub(crate) struct TaskStart {
    /// Exact start event in the terminal's source.
    pub(crate) event_id: String,
    /// Receipt position used to qualify the snapshot anchor.
    pub(crate) position: i64,
    /// Capture stream carrying both the start and terminal events.
    pub(crate) producer_id: String,
    /// Generation of the capture stream, independent of Journal arrival.
    pub(crate) producer_epoch: String,
    /// Producer sequence at the actual start.
    pub(crate) start_sequence: i64,
    /// Producer sequence at the actual terminal event.
    pub(crate) terminal_sequence: i64,
    /// Observed logical session containing the task.
    pub(crate) session_id: String,
    /// Complete observed input with duplicate keys excluded.
    pub(crate) input: Json<Map<String, Value>>,
}

/// Require native producer order and an unambiguous root.
///
/// A Journal receipt position alone cannot establish start-before-result order.
/// An isolated single-task attempt can also require sole use of its source.
pub(crate) async fn correlated_start(
    tx: &mut PgConnection,
    terminal: &EventRef,
    after: i64,
    through: i64,
    require_only_task: bool,
) -> Result<Option<TaskStart>, sqlx::Error> {
    sqlx::query_as(
        "SELECT start.event_id, start.position, start.session_id,
             start.producer_id, start.producer_epoch,
             start.producer_sequence AS start_sequence,
             terminal.producer_sequence AS terminal_sequence,
             CASE WHEN (start.observation #>> '{payload,input,text}') IS JSON OBJECT WITH UNIQUE KEYS
               THEN (start.observation #>> '{payload,input,text}')::jsonb END AS input
         FROM journal_events terminal
         JOIN journal_events start ON start.source_id = terminal.source_id
             AND start.run_id = terminal.run_id AND start.session_id = terminal.session_id
             AND start.producer_id = terminal.producer_id
             AND start.producer_epoch = terminal.producer_epoch
             AND start.producer_sequence < terminal.producer_sequence
         WHERE terminal.source_id = $1 AND terminal.event_id = $2
             AND terminal.position > $3 AND terminal.position <= $4
             AND start.position > $3 AND start.position <= $4
             AND start.observation #>> '{payload,kind}' = 'task_started'
             AND start.observation #>> '{payload,input,status}' = 'available'
             AND (start.observation #>> '{payload,input,text}') IS JSON OBJECT WITH UNIQUE KEYS
             AND NOT EXISTS (
                 SELECT 1 FROM journal_events sibling WHERE sibling.source_id = start.source_id
                   AND sibling.run_id <> start.run_id AND sibling.position <= $4
                   AND (($5 AND sibling.position > $3) OR sibling.session_id = start.session_id)
                   AND sibling.observation #>> '{payload,kind}' = 'task_started'
             )",
    )
    .bind(&terminal.source_id)
    .bind(&terminal.event_id)
    .bind(after)
    .bind(through)
    .bind(require_only_task)
    .fetch_optional(tx)
    .await
}

/// Fingerprint the prepared session and complete input without selecting application fields.
pub(in crate::checks) fn input_digest(
    session_id: &str,
    input: &Map<String, Value>,
) -> Result<[u8; 32], CheckError> {
    let bytes = serde_json::to_vec(input)?;
    if !valid_text(session_id, 128) || input.is_empty() || bytes.len() > MAX_TASK_INPUT_BYTES {
        return Err(CheckError::Invalid);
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
pub(in crate::checks) async fn matching_start(
    tx: &mut PgConnection,
    actor: &CheckActor,
    check: &CheckRef,
    subject: &EventRef,
    through: i64,
    data: &CheckInputDataRef,
) -> Result<Option<String>, CheckError> {
    let plan = sqlx::query_as::<_, Plan>(
        "SELECT planned_slot IS NOT NULL AS planned, task_input_digest, planned_through
         FROM check_input_data WHERE data_id = $1 AND approval_id = $2",
    )
    .bind(&data.id)
    .bind(&check.id)
    .fetch_optional(&mut *tx)
    .await?
    .ok_or(CheckError::NotFound)?;
    if !plan.planned {
        return Ok(None);
    }
    let (Some(digest), Some(planned_through)) = (plan.task_input_digest, plan.planned_through)
    else {
        return Err(CheckError::NotFound);
    };
    if !actor.owner {
        return Err(CheckError::Forbidden);
    }
    let used_elsewhere: bool = sqlx::query_scalar(
        "SELECT EXISTS (SELECT 1 FROM check_inputs i WHERE i.data_id = $1
         AND (i.source_id, i.event_id) <> ($2, $3))",
    )
    .bind(&data.id)
    .bind(&subject.source_id)
    .bind(&subject.event_id)
    .fetch_one(&mut *tx)
    .await?;
    if used_elsewhere {
        return Err(CheckError::NotFound);
    }
    let start = correlated_start(tx, subject, planned_through, through, false)
        .await?
        .ok_or(CheckError::NotFound)?;
    if input_digest(&start.session_id, &start.input)
        .map_err(|_| CheckError::NotFound)?
        .as_slice()
        != digest
    {
        return Err(CheckError::NotFound);
    }
    Ok(Some(start.event_id))
}

#[cfg(test)]
mod tests {
    //! Exercise task correlation at the PostgreSQL boundary with controlled event ordering.

    use memscope_protocol::evidence::EventRef;
    use serde_json::{Value, json};
    use sqlx::{PgConnection, PgPool};
    use uuid::Uuid;

    use super::correlated_start;

    /// Write only the columns needed for the correlation query.
    async fn event(
        tx: &mut PgConnection,
        run: Uuid,
        session: &str,
        position: i64,
        sequence: i64,
        payload: &Value,
    ) -> EventRef {
        let event = EventRef {
            source_id: "execution".into(),
            event_id: Uuid::new_v4().to_string(),
        };
        sqlx::query("INSERT INTO run_bindings VALUES ($1, $2) ON CONFLICT DO NOTHING")
            .bind(run.to_string())
            .bind(session)
            .execute(&mut *tx)
            .await
            .unwrap();
        sqlx::query(
            "INSERT INTO journal_events (source_id, event_id, position, observation)
         VALUES ($1, $2, $3, $4)",
        )
        .bind(&event.source_id)
        .bind(&event.event_id)
        .bind(position)
        .bind(json!({
            "run_id": run,
            "session_id": session,
            "producer_id": "fixture-producer",
            "producer_epoch": "fixture-epoch",
            "sequence": sequence.to_string(),
            "payload": payload
        }))
        .execute(tx)
        .await
        .unwrap();
        event
    }

    #[sqlx::test]
    #[ignore = "requires a disposable PostgreSQL server"]
    async fn correlates_one_root_with_native_order_and_complete_input(pool: PgPool) {
        let mut tx = pool.begin().await.unwrap();
        sqlx::query(
            "INSERT INTO journal_sources (kind, source_id) VALUES ('execution', 'execution')",
        )
        .execute(&mut *tx)
        .await
        .unwrap();
        let start_input = |text: &str| json!({"kind": "task_started", "input": {"status": "available", "text": text}});
        let result = json!({"kind": "task_result", "outcome": "completed"});
        let current = Uuid::new_v4();
        let input = start_input(r#"{"request_id":"admitted"}"#);
        let start = event(&mut tx, current, "session", 1, 1, &input).await;
        let terminal = event(&mut tx, current, "session", 2, 2, &result).await;
        let matched = correlated_start(&mut tx, &terminal, 0, 2, true)
            .await
            .unwrap()
            .unwrap();
        assert_eq!(matched.event_id, start.event_id);
        assert_eq!(matched.position, 1);
        assert_eq!(matched.input["request_id"], "admitted");
        assert_eq!(matched.producer_id, "fixture-producer");
        assert_eq!(matched.producer_epoch, "fixture-epoch");
        assert_eq!((matched.start_sequence, matched.terminal_sequence), (1, 2));
        assert!(
            correlated_start(&mut tx, &terminal, 1, 2, true)
                .await
                .unwrap()
                .is_none()
        );
        assert!(
            correlated_start(&mut tx, &terminal, 0, 1, true)
                .await
                .unwrap()
                .is_none()
        );

        event(&mut tx, Uuid::new_v4(), "sibling", 3, 3, &input).await;
        assert!(
            correlated_start(&mut tx, &terminal, 0, 3, true)
                .await
                .unwrap()
                .is_none()
        );
        assert!(
            correlated_start(&mut tx, &terminal, 0, 3, false)
                .await
                .unwrap()
                .is_some()
        );

        let reversed = Uuid::new_v4();
        event(&mut tx, reversed, "reversed", 4, 5, &input).await;
        let reversed_terminal = event(&mut tx, reversed, "reversed", 5, 4, &result).await;
        assert!(
            correlated_start(&mut tx, &reversed_terminal, 3, 5, true)
                .await
                .unwrap()
                .is_none()
        );

        let ambiguous = Uuid::new_v4();
        let duplicate = start_input(r#"{"request_id":"admitted","request_id":"other"}"#);
        event(&mut tx, ambiguous, "duplicate-keys", 6, 6, &duplicate).await;
        let ambiguous_terminal = event(&mut tx, ambiguous, "duplicate-keys", 7, 7, &result).await;
        assert!(
            correlated_start(&mut tx, &ambiguous_terminal, 5, 7, true)
                .await
                .unwrap()
                .is_none()
        );
    }
}
