//! Qualify native revisions using the actual trusted change entry.

use memscope_protocol::evidence::EventRef;
use serde::Serialize;
use sqlx::PgConnection;

/// Complete operands from the exact events admitted under the approval.
#[derive(Serialize, sqlx::FromRow)]
pub(in crate::checks) struct Transition {
    pub(super) earlier_event: Option<String>,
    pub(super) notice_source: String,
    pub(super) notice_event: String,
    pub(super) before: Option<String>,
    pub(super) after: String,
    pub(super) notice: String,
}

impl Transition {
    /// Find a direct input at the same position presented to the reviewer.
    pub(in crate::checks) fn source_text(&self, slot: usize) -> Option<&str> {
        self.before
            .as_deref()
            .into_iter()
            .chain([self.notice.as_str()])
            .nth(slot)
    }

    /// Exact text committed by the reviewed native write.
    pub(in crate::checks) fn stored_text(&self) -> &str {
        &self.after
    }
}

pub(in crate::checks) async fn evidence(
    tx: &mut PgConnection,
    subject: &EventRef,
    through: i64,
) -> Result<Option<Transition>, sqlx::Error> {
    let transition = sqlx::query_as(
        "SELECT earlier_event, before_body AS before, after_body AS after,
                notice_source, notice_event, notice
           FROM reviewable_state_change_at($1, $2, $3)",
    )
    .bind(&subject.source_id)
    .bind(&subject.event_id)
    .bind(through)
    .fetch_optional(tx)
    .await?;
    Ok(transition)
}
