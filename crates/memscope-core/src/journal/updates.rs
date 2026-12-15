//! Journal wakeups for durable public checks, Findings, and comparisons.

use std::time::Duration;

use sqlx::postgres::PgListener;

use crate::Journal;

impl Journal {
    /// Wake a trusted local subscriber after public evidence changes commit.
    ///
    /// The callback receives no evidence or identifiers. It also runs when the
    /// listener reconnects so clients can reread authorized state after a gap.
    /// Dropping this future stops the subscription.
    pub async fn watch_workbench_updates(&self, changed: impl Fn()) {
        loop {
            if let Ok(mut listener) = PgListener::connect_with(&self.pool).await
                && listener.listen("memscope_workbench_changed").await.is_ok()
            {
                changed();
                while listener.try_recv().await.is_ok() {
                    changed();
                }
            }
            tokio::time::sleep(Duration::from_secs(2)).await;
        }
    }
}
