//! Resolve an explicitly linked history row to the time of its own task.

use memscope_protocol::evidence::EventRef;
use memscope_protocol::observation::{BusinessTime, Observation, ObservationEvent};
use sqlx::{PgConnection, types::Json};

use crate::evidence::business_time::{matches_message, matches_task_input};

/// Trust only the reference on this native row in the qualified extraction.
/// An exact text match validates a selected input, never locates a task.
pub(crate) async fn original_time(
    tx: &mut PgConnection,
    extraction: &EventRef,
    through: i64,
    start: usize,
    text: &str,
) -> Result<Option<BusinessTime>, sqlx::Error> {
    let Some(start) = i64::try_from(start).ok() else {
        return Ok(None);
    };
    let rows = sqlx::query_as::<_, (String, Json<Observation>, String)>(
        "SELECT task.source_id, task.observation, name.value ->> 'input_at'
         FROM journal_events extraction
         CROSS JOIN LATERAL jsonb_array_elements(
             extraction.observation #> '{payload,inputs,recent_message_sources}'
         ) name(value)
         JOIN journal_events task ON task.source_id = name.value ->> 'source_id'
             AND task.event_id = name.value ->> 'event_id'
             AND task.session_id = extraction.session_id
             AND task.run_id IS DISTINCT FROM extraction.run_id
         JOIN journal_sources execution ON execution.source_id = task.source_id
             AND execution.kind = 'execution'
         WHERE extraction.source_id = $1 AND extraction.event_id = $2
             AND extraction.position <= $3 AND task.position <= $3
             AND name.value ->> 'start' = $4::bigint::text
             AND task.observation #>> '{payload,kind}' = 'task_started'
         LIMIT 2",
    )
    .bind(&extraction.source_id)
    .bind(&extraction.event_id)
    .bind(through)
    .bind(start)
    .fetch_all(tx)
    .await?;
    let Ok([(source, Json(task), pointer)]): Result<[_; 1], _> = rows.try_into() else {
        return Ok(None);
    };
    let ObservationEvent::TaskStarted { input } = task.payload else {
        return Ok(None);
    };
    Ok(task
        .request_context
        .map(|context| context.business_time)
        .filter(|time| {
            matches_message(&input, &pointer, text)
                && matches_task_input(time, &source, &task.event_id, &input)
        }))
}
