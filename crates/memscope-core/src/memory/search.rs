//! Bounded literal searches over retained memory versions.

use memscope_protocol::evidence::{MemorySearchHit, MemorySearchResults};

use crate::{Error, Journal};

/// Maximum number of exact versions in one search response.
const SEARCH_RESULT_LIMIT: u16 = 100;

impl Journal {
    /// Search the registered backend source with a literal Unicode substring.
    ///
    /// Search case-folds the query and the stored text. It reads one bounded
    /// page in Journal receipt order and does not call the native backend.
    /// Short or punctuation-only queries can require a scan. A database
    /// statement deadline applies independently of the result limit.
    ///
    /// # Errors
    /// Rejects unauthorized, empty, oversized, and NUL-containing queries.
    /// Reports a deadline separately from a completed search with no matches.
    pub async fn search_versions(
        &self,
        token: &str,
        query: &str,
    ) -> Result<MemorySearchResults, Error> {
        self.authorize_read(token)?;
        if query.is_empty() || query.chars().count() > 128 || query.contains('\0') {
            return Err(Error::InvalidSearchQuery);
        }

        let mut transaction = self.pool.begin().await?;
        sqlx::query("SET LOCAL statement_timeout = '750ms'")
            .execute(&mut *transaction)
            .await?;
        let rows: Vec<(String, String, String, String, String)> = sqlx::query_as(
            "SELECT v.source_id, v.version_id, v.native_id, e.event_id, v.body
             FROM memory_version_content v
             JOIN journal_events e ON e.position = v.position AND e.source_id = v.source_id
             WHERE v.source_id = $1
               AND casefold(v.body COLLATE pg_catalog.pg_unicode_fast)
                   LIKE casefold($2 COLLATE pg_catalog.pg_unicode_fast) ESCAPE '!'
             ORDER BY v.position DESC LIMIT $3",
        )
        .bind(&self.sources.backend.id)
        .bind(literal_pattern(query))
        .bind(i64::from(SEARCH_RESULT_LIMIT + 1))
        // Trigram selectivity depends on the actual bound search term.
        .persistent(false)
        .fetch_all(&mut *transaction)
        .await
        .map_err(|error| {
            if error
                .as_database_error()
                .and_then(sqlx::error::DatabaseError::code)
                .is_some_and(|code| code == "57014")
            {
                return Error::SearchTimedOut;
            }
            Error::Storage(error)
        })?;
        transaction.commit().await?;
        Ok(MemorySearchResults {
            truncated: rows.len() > usize::from(SEARCH_RESULT_LIMIT),
            versions: rows
                .into_iter()
                .take(usize::from(SEARCH_RESULT_LIMIT))
                .map(
                    |(source_id, version_id, native_id, captured_by, text)| MemorySearchHit {
                        source_id,
                        version_id,
                        native_id,
                        captured_by,
                        text,
                    },
                )
                .collect(),
        })
    }
}

/// Escape wildcards before building the bound SQL substring pattern.
fn literal_pattern(query: &str) -> String {
    let mut pattern = String::with_capacity(query.len() + 2);
    pattern.push('%');
    for character in query.chars() {
        if matches!(character, '!' | '%' | '_') {
            pattern.push('!');
        }
        pattern.push(character);
    }
    pattern.push('%');
    pattern
}
