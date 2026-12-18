//! Accept out-of-order content uploads independently of event publication.
//!
//! A field becomes readable only after its complete ordered byte stream
//! matches the committed length, part count and digest.

use memscope_protocol::evidence::{ContentPart, ContentRecord};
use sha2::{Digest, Sha256};
use sqlx::{PgConnection, PgPool};

use super::{CHUNK_BYTES, digest_matches};
use crate::Error;
use crate::evidence::valid_event_id;

/// Store content-only uploads without acquiring the observation cursor lock.
pub(crate) async fn append(
    pool: &PgPool,
    source: &str,
    records: Vec<ContentRecord>,
) -> Result<(), Error> {
    let mut chunks: Vec<_> = records
        .into_iter()
        .map(|record| match record {
            ContentRecord::Chunk(chunk)
                if valid_event_id(&chunk.event_id)
                    && !chunk.text.is_empty()
                    && i64::try_from(chunk.text.len()).is_ok_and(|len| len <= CHUNK_BYTES) =>
            {
                Ok(chunk)
            }
            _ => Err(Error::InvalidBatch),
        })
        .collect::<Result<_, _>>()?;
    // Use the same object lock order in each transaction.
    chunks.sort_unstable_by(|left, right| {
        (&left.event_id, left.field).cmp(&(&right.event_id, right.field))
    });
    let mut transaction = pool.begin().await?;
    for chunk in &chunks {
        insert_chunk(&mut transaction, source, chunk).await?;
    }
    transaction.commit().await?;
    Ok(())
}

/// Lock one manifest, then count only new chunks and verify the last submission.
async fn insert_chunk(
    connection: &mut PgConnection,
    source: &str,
    chunk: &ContentPart,
) -> Result<(), Error> {
    let (content_id, expected_bytes, expected_chunks, digest, received_bytes, received_chunks): (
        i64, i64, i64, String, i64, i64,
    ) = sqlx::query_as(
        "SELECT o.content_id, o.byte_length, o.chunk_count, o.sha256, o.received_bytes, o.received_chunks
           FROM content_refs r JOIN content_objects o USING (content_id)
          WHERE r.source_id = $1 AND r.event_id = $2 AND r.field = $3
          FOR UPDATE OF o",
    )
    .bind(source)
    .bind(&chunk.event_id)
    .bind(chunk.field.as_str())
    .fetch_optional(&mut *connection)
    .await?
    .ok_or(Error::NotFound)?;

    let index = i64::from(chunk.index);
    if index >= expected_chunks {
        return Err(Error::InvalidBatch);
    }
    let text = chunk.text.as_bytes();
    let inserted = sqlx::query(
        "INSERT INTO content_chunks (content_id, chunk_index, bytes) VALUES ($1, $2, $3)
         ON CONFLICT DO NOTHING",
    )
    .bind(content_id)
    .bind(index)
    .bind(text)
    .execute(&mut *connection)
    .await?
    .rows_affected()
        != 0;
    if !inserted {
        let identical: bool = sqlx::query_scalar(
            "SELECT bytes = $3 FROM content_chunks WHERE content_id = $1 AND chunk_index = $2",
        )
        .bind(content_id)
        .bind(index)
        .bind(text)
        .fetch_one(connection)
        .await?;
        return if identical {
            Ok(())
        } else {
            Err(Error::Conflict)
        };
    }

    let bytes = received_bytes + i64::try_from(text.len()).map_err(|_| Error::InvalidBatch)?;
    let chunks = received_chunks + 1;
    let remaining = expected_chunks - chunks;
    if !(remaining..=remaining * CHUNK_BYTES).contains(&(expected_bytes - bytes)) {
        return Err(Error::InvalidBatch);
    }
    if remaining == 0 {
        verify_digest(connection, content_id, expected_chunks, &digest).await?;
    }
    sqlx::query(
        "UPDATE content_objects SET received_bytes = $2, received_chunks = $3, verified = $4
          WHERE content_id = $1",
    )
    .bind(content_id)
    .bind(bytes)
    .bind(chunks)
    .bind(remaining == 0)
    .execute(connection)
    .await?;
    Ok(())
}

/// Verify the assembled content without materializing its entire body in memory.
async fn verify_digest(
    connection: &mut PgConnection,
    content_id: i64,
    expected_chunks: i64,
    expected_digest: &str,
) -> Result<(), Error> {
    let mut digest = Sha256::new();
    let mut index = 0;
    while index < expected_chunks {
        let page: Vec<(i64, Vec<u8>)> = sqlx::query_as(
            "SELECT chunk_index, bytes FROM content_chunks
             WHERE content_id = $1 AND chunk_index >= $2 ORDER BY chunk_index LIMIT 32",
        )
        .bind(content_id)
        .bind(index)
        .fetch_all(&mut *connection)
        .await?;
        if page.is_empty() {
            return Err(Error::Conflict);
        }
        for (chunk_index, bytes) in page {
            if index != chunk_index {
                return Err(Error::Conflict);
            }
            digest.update(bytes);
            index += 1;
        }
    }
    if !digest_matches(&digest.finalize(), expected_digest) {
        return Err(Error::Conflict);
    }
    Ok(())
}
