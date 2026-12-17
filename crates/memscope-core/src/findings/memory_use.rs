//! Read the retained evidence of actual model input for an exact Finding.

use memscope_protocol::FindingMemoryUse;
use sqlx::types::Json;

use super::parse_revision;
use crate::{Error, Journal};

impl Journal {
    /// Read one qualified use with the operator's current Journal grant.
    ///
    /// Return no witness when the revision has no current qualified use or
    /// when the original reviewed inputs or recorded request are unavailable.
    /// The link carries a separate evidence cut for inspecting the model input.
    ///
    /// # Errors
    /// Rejects unauthorized reads and returns not found for private, unknown
    /// or malformed Finding references.
    pub async fn finding_memory_use(
        &self,
        token: &str,
        id: &str,
        revision: &str,
    ) -> Result<Option<FindingMemoryUse>, Error> {
        self.authorize_read(token)?;
        let revision = parse_revision(revision)?;
        let result = sqlx::query_scalar::<_, Option<Json<FindingMemoryUse>>>(
            "SELECT witness.evidence FROM public_finding_revisions finding
             LEFT JOIN LATERAL (
                 SELECT jsonb_build_object(
                     'context', jsonb_build_object('source_id', context.source_id, 'event_id', context.event_id),
                     'through', GREATEST(review.through, context.position, signal.retrieval_position)::text
                 ) AS evidence
                 FROM finding_use_signals signal
                 JOIN current_reviewed_memory_writes review USING (finding_revision)
                 JOIN journal_events context ON context.position = signal.context_position
                 LEFT JOIN content_refs owner ON owner.source_id = context.source_id
                    AND owner.event_id = context.event_id AND owner.field = 'model_request'
                 LEFT JOIN content_objects request ON request.content_id = owner.content_id
                 WHERE signal.finding_revision = finding.revision AND (
                     (
                         context.observation #>> '{payload,request,status}' = 'available'
                         AND context.observation #>> '{payload,request,text}' IS NOT NULL
                     ) OR (
                         context.observation #>> '{payload,request,status}' = 'not_captured'
                         AND request.verified AND request.source_complete AND request.byte_length <= 262144
                     )
                 )
             ) witness ON true
             WHERE finding.finding_id = $1 AND finding.revision = $2",
        )
        .bind(id)
        .bind(revision)
        .fetch_optional(&self.pool)
        .await?
        .ok_or(Error::NotFound)?;
        Ok(result.map(|Json(witness)| witness))
    }
}
