//! Page the Workbench's public check exceptions without admitting new Findings.

use std::collections::HashMap;

use memscope_protocol::check::CheckResult;
use memscope_protocol::finding::{FindingListItem, FindingPage};
use sqlx::{FromRow, QueryBuilder, types::Json};

use super::{FINDING_QUERY, FindingRow, INBOX_LIMIT};
use crate::{Error, Journal};

#[derive(FromRow)]
struct ListRow {
    id: String,
    revision: Option<i64>,
    result: Json<CheckResult>,
    preview: Option<String>,
}

impl Journal {
    /// List current violations and inconclusive checks under the Journal read grant.
    /// Pagination uses the immutable check identity even if its result is superseded.
    ///
    /// # Errors
    /// Rejects invalid read grants, malformed cursors or Journal storage failures.
    pub async fn finding_page(
        &self,
        token: &str,
        after: Option<&str>,
    ) -> Result<FindingPage, Error> {
        self.authorize_read(token)?;
        if after.is_some_and(|id| id.is_empty() || id.len() > 128) {
            return Err(Error::InvalidEvidenceRequest);
        }
        let mut tx = self.pool.begin().await?;
        sqlx::query("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            .execute(&mut *tx)
            .await?;
        let mut rows = sqlx::query_as::<_, ListRow>(include_str!("list.sql"))
            .bind(after)
            .bind(i64::from(INBOX_LIMIT) + 1)
            .fetch_all(&mut *tx)
            .await?;
        let more = rows.len() > usize::from(INBOX_LIMIT);
        rows.truncate(usize::from(INBOX_LIMIT));
        let next = rows.last().filter(|_| more).map(|last| last.id.clone());
        let revisions: Vec<_> = rows.iter().filter_map(|row| row.revision).collect();
        let mut violations = HashMap::with_capacity(revisions.len());
        if !revisions.is_empty() {
            let mut query = QueryBuilder::new(FINDING_QUERY);
            query
                .push(" WHERE f.revision = ANY(")
                .push_bind(&revisions)
                .push(")");
            for row in query
                .build_query_as::<FindingRow>()
                .fetch_all(&mut *tx)
                .await?
            {
                violations.insert(row.revision, row.inbox_entry());
            }
        }
        tx.commit().await?;
        let items = rows
            .into_iter()
            .map(|row| match row.revision {
                Some(revision) => violations
                    .remove(&revision)
                    .map(|entry| FindingListItem::Violation { entry })
                    .ok_or(Error::NotFound),
                None => Ok(FindingListItem::Inconclusive {
                    check: row.result.0,
                    preview: row.preview,
                }),
            })
            .collect::<Result<_, _>>()?;
        Ok(FindingPage { items, next })
    }
}
