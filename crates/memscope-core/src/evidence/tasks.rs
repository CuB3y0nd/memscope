//! Independent, bounded list of observed Agent tasks for Activity.

use memscope_protocol::evidence::JournalPosition;
use memscope_protocol::observation::{CapturedText, TaskOutcome};
use serde::{Deserialize, Serialize};
use sqlx::types::Json;

use crate::{Error, Journal};

/// A recorded start and the latest available terminal status at this cut.
#[derive(Deserialize, Serialize)]
pub struct TaskEntry {
    /// Source reporting the actual task entry.
    pub source_id: String,
    /// Run identity in that source.
    pub run_id: String,
    /// Input recorded at task entry.
    pub input: CapturedText,
    /// Terminal evidence observed for this exact source, run and session.
    pub outcome: Option<TaskOutcome>,
}

/// Recent task starts independently of the observation page.
#[derive(Serialize)]
pub struct TaskList {
    /// Journal position shared by every entry and terminal status.
    pub through: JournalPosition,
    /// Entries ordered by most recent start first.
    pub tasks: Vec<TaskEntry>,
    /// Older task starts are available through Activity's observation history.
    pub truncated: bool,
}

impl Journal {
    /// Read recent Agent tasks. Verified administrative notices stay in the
    /// observation history and can still be opened by their evidence references.
    ///
    /// # Errors
    /// Denies unauthorized readers and propagates Journal storage failures.
    pub async fn task_list(&self, token: &str) -> Result<TaskList, Error> {
        const LIMIT: u16 = 100;
        self.authorize_read(token)?;
        let (through, Json(mut tasks)) = sqlx::query_as::<_, (i64, Json<Vec<TaskEntry>>)>(
            "SELECT cut.position, coalesce((
               SELECT jsonb_agg(jsonb_build_object(
                 'source_id', entry.source_id, 'run_id', entry.run_id,
                 'input', entry.observation #> '{payload,input}',
                 'outcome', (
                   SELECT terminal.observation #>> '{payload,outcome}'
                   FROM journal_events terminal
                   WHERE terminal.source_id = entry.source_id AND terminal.run_id = entry.run_id
                     AND terminal.session_id IS NOT DISTINCT FROM entry.session_id
                     AND terminal.position <= cut.position
                     AND terminal.observation #>> '{payload,kind}' = 'task_result'
                   ORDER BY terminal.position DESC LIMIT 1
                 )) ORDER BY entry.position DESC)
               FROM (
                 SELECT start.source_id, start.run_id, start.session_id,
                        start.position, start.observation
                 FROM journal_events start
                 WHERE start.run_id IS NOT NULL AND start.position <= cut.position
                   AND start.observation #>> '{payload,kind}' = 'task_started'
                   AND NOT EXISTS (
                     SELECT 1 FROM trusted_change_notices notice
                     WHERE notice.position = start.position
                   )
                 ORDER BY start.position DESC LIMIT $1
               ) entry
            ), '[]'::jsonb)
            FROM journal_cursor cut",
        )
        .bind(i64::from(LIMIT) + 1)
        .fetch_one(&self.pool)
        .await?;
        let truncated = tasks.len() > usize::from(LIMIT);
        tasks.truncate(usize::from(LIMIT));
        Ok(TaskList {
            through: JournalPosition::try_from(through.to_string())
                .map_err(|_| Error::InvalidEvidenceRequest)?,
            tasks,
            truncated,
        })
    }
}
