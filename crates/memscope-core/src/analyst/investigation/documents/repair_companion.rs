//! Resolve one owner-bound slot from the failed repair in the original Journal.

use memscope_protocol::finding::FindingRef;
use memscope_protocol::investigation::evidence::{
    LinkedEvidenceKind as Kind, Origin, RepairCompanion,
};
use sqlx::types::Json;
use uuid::Uuid;

use super::{Document, EvidenceCut, Scope};
use crate::experiments::original_for_write;
use crate::findings::parse_revision;
use crate::{Error, Journal};

impl Journal {
    /// Read the pinned companion from its current evidence owner. Use the
    /// same resolution to reauthorize citations after the proposal is saved.
    pub(in crate::analyst::investigation) async fn repair_companion(
        &self,
        finding: &FindingRef,
        scope: &Scope,
        cut: EvidenceCut,
        kind: Kind,
        (experiment, recall_position): (Uuid, usize),
    ) -> Result<Option<Document>, Error> {
        if !scope.prepared || !kind.is_repair_companion() {
            return Ok(None);
        }
        let revision = parse_revision(&finding.revision)?;
        let mut tx = self.pool.begin().await?;
        sqlx::query("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            .execute(&mut *tx)
            .await?;
        let slots: Option<Json<Vec<RepairCompanion>>> = sqlx::query_scalar(
            "SELECT COALESCE(attempt.repair_feedback->'related_memories', '[]'::jsonb)
             FROM public_finding_revisions f
             JOIN finding_investigations work ON work.finding_revision = f.revision
             JOIN LATERAL (
                 SELECT experiment_id, repair_feedback, stops
                 FROM finding_experiment_attempts
                 WHERE finding_revision = f.revision AND revisable AND round < 3
                 ORDER BY execution DESC LIMIT 1
             ) attempt ON attempt.experiment_id = $3
             WHERE f.finding_id = $1 AND f.revision = $2 AND f.current
               AND work.interrupted_at IS NULL
               AND attempt.stops @> '[\"answer_not_fixed\"]'::jsonb",
        )
        .bind(&finding.id)
        .bind(revision)
        .bind(experiment)
        .fetch_optional(&mut *tx)
        .await?;
        let Some(Json(slots)) = slots else {
            return Ok(None);
        };
        let mut matching = slots
            .into_iter()
            .filter(|slot| slot.recall_position == recall_position);
        let Some(RepairCompanion { write, .. }) = matching.next() else {
            return Ok(None);
        };
        if matching.next().is_some()
            || write.source_id != scope.result.subject.source_id
            || write == scope.result.subject
        {
            return Ok(None);
        }

        let body: Option<String> = sqlx::query_scalar(
            "SELECT v.body FROM journal_events event JOIN memory_version_content v
               ON v.source_id = event.source_id AND v.position = event.position
              AND v.version_id = event.observed_version_id
             WHERE event.source_id = $1 AND event.event_id = $2 AND event.position <= $3
               AND event.observation #>> '{payload,kind}' = 'mutation'
               AND event.observation #>> '{payload,change}' = 'write' AND v.body IS NOT NULL",
        )
        .bind(&write.source_id)
        .bind(&write.event_id)
        .bind(cut.through.get())
        .fetch_optional(&mut *tx)
        .await?;
        let Some(body) = body else { return Ok(None) };
        let (event, source_offset, text, source_time) = if kind == Kind::RepairCompanionMemory {
            (write, None, body, None)
        } else {
            let Some(source) = original_for_write(&mut tx, &write, cut.through.get()).await? else {
                return Ok(None);
            };
            (
                source.extraction,
                Some(source.offset),
                source.text,
                source.time.map(Box::new),
            )
        };
        tx.commit().await?;
        Ok(Some(Document {
            origin: Origin::RepairCompanion {
                field: kind,
                experiment,
                recall_position,
                event,
                source_offset,
            },
            text,
            anchor: None,
            source_time,
        }))
    }
}
