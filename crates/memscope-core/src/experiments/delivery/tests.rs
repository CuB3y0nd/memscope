//! Check producer claims against actual PostgreSQL rows and immutable cutoffs.

use std::collections::BTreeMap;

use serde_json::json;
use sqlx::{PgConnection, PgPool};
use uuid::Uuid;

use super::{
    AttemptCompletion, CaptureEndGap, CaptureReportIssue, DrainOutcome, ProducerEnding, reconcile,
};
use crate::experiments::JournalAdmission;
use memscope_protocol::coverage::ProducerSequence;
use memscope_protocol::evidence::JournalPosition;

const BACKEND: &str = "backend";
const EXECUTION: &str = "execution";
const RUN: &str = "run";
const PRODUCER: &str = "05536799-8790-44fa-af8a-d008be1a8c1c";
const EPOCH: &str = "aafc6373-ef21-4b1e-b7cc-6f61ed68d25f";
const OTHER_EPOCH: &str = "c2ba582a-71ac-4593-9a3f-7d29ac98fac4";

fn position(value: i64) -> JournalPosition {
    JournalPosition::try_from(value.to_string()).unwrap()
}

fn claim() -> ProducerEnding {
    ProducerEnding {
        producer_id: PRODUCER.into(),
        producer_epoch: EPOCH.into(),
        last_allocated_sequence: Some(ProducerSequence::try_from("0".to_owned()).unwrap()),
        earlier_epochs_omitted: false,
        known_lost: 0,
        unconfirmed: 0,
        unsettled: 0,
        delivery: DrainOutcome::Drained,
    }
}

#[test]
fn distinguishes_exact_counts_above_json_number_precision() {
    let mut report = claim();
    report.unconfirmed = 9_007_199_254_740_993;
    let value = serde_json::to_value(&report).unwrap();
    assert_eq!(value["unconfirmed"], "9007199254740993");
    assert_eq!(
        serde_json::from_value::<ProducerEnding>(value).unwrap(),
        report
    );
}

/// Seed journal relationships directly to control the exact loss and epoch.
async fn event(tx: &mut PgConnection, source: &str, through: i64, epoch: &str) -> String {
    let id = Uuid::new_v4().to_string();
    let kind = match (source, epoch) {
        (_, OTHER_EPOCH) => "operation",
        (BACKEND, _) => "retrieval",
        _ => "task_result",
    };
    sqlx::query(
        "INSERT INTO journal_events (source_id, event_id, position, observation)
         VALUES ($1, $2, $3, $4)",
    )
    .bind(source)
    .bind(&id)
    .bind(through)
    .bind(json!({
        "run_id": RUN,
        "session_id": "session",
        "producer_id": PRODUCER,
        "producer_epoch": epoch,
        "sequence": "0",
        "payload": {"kind": kind}
    }))
    .execute(tx)
    .await
    .unwrap();
    id
}

#[sqlx::test]
#[ignore = "requires a disposable PostgreSQL server"]
async fn confirms_only_the_numbered_sources_and_available_content_at_the_attempt_cut(pool: PgPool) {
    let mut tx = pool.begin().await.unwrap();
    sqlx::query(
        "INSERT INTO journal_sources (kind, source_id)
         VALUES ('backend', 'backend'), ('execution', 'execution')",
    )
    .execute(&mut *tx)
    .await
    .unwrap();
    sqlx::query("INSERT INTO run_bindings (run_id, session_id) VALUES ('run', 'session')")
        .execute(&mut *tx)
        .await
        .unwrap();
    event(&mut tx, BACKEND, 1, EPOCH).await;
    let terminal = event(&mut tx, EXECUTION, 2, EPOCH).await;
    let admitted = JournalAdmission {
        journal_id: Uuid::new_v4(),
        through: position(0),
        backend_source: BACKEND.into(),
        execution_source: EXECUTION.into(),
    };
    let mut completion = AttemptCompletion {
        reports: BTreeMap::from([(BACKEND.into(), Some(claim()))]),
        issue: None,
    };
    let missing = reconcile(&mut tx, &admitted, position(2), &[RUN.into()], &completion)
        .await
        .unwrap();
    assert_eq!(missing.sources[1].gaps, [CaptureEndGap::MissingReport]);
    completion.reports.insert(EXECUTION.into(), None);
    let unavailable = reconcile(&mut tx, &admitted, position(2), &[RUN.into()], &completion)
        .await
        .unwrap();
    assert_eq!(
        unavailable.sources[1].gaps,
        [CaptureEndGap::UnavailableReport]
    );
    assert!(!missing.matches_claims(&completion).unwrap());
    completion.reports.insert(EXECUTION.into(), Some(claim()));

    let complete = reconcile(&mut tx, &admitted, position(2), &[RUN.into()], &completion)
        .await
        .unwrap();
    assert!(complete.complete());
    assert!(
        complete
            .sources
            .iter()
            .all(|source| { source.reconciliation.as_ref().unwrap().observed == 1 })
    );

    let execution = completion
        .reports
        .get_mut(EXECUTION)
        .unwrap()
        .as_mut()
        .unwrap();
    execution.last_allocated_sequence = Some(ProducerSequence::try_from("1".to_owned()).unwrap());
    let incomplete = reconcile(&mut tx, &admitted, position(2), &[RUN.into()], &completion)
        .await
        .unwrap();
    assert_eq!(incomplete.sources[1].gaps, [CaptureEndGap::SequenceGap]);
    assert_eq!(
        incomplete.sources[1]
            .reconciliation
            .as_ref()
            .unwrap()
            .missing,
        1
    );
    completion.reports.insert(EXECUTION.into(), Some(claim()));

    event(&mut tx, EXECUTION, 3, OTHER_EPOCH).await;
    let foreign = reconcile(&mut tx, &admitted, position(3), &[RUN.into()], &completion)
        .await
        .unwrap();
    assert_eq!(foreign.sources[1].gaps, [CaptureEndGap::StreamMismatch]);
    completion
        .reports
        .insert("unregistered".into(), Some(claim()));
    let unregistered = reconcile(&mut tx, &admitted, position(3), &[RUN.into()], &completion)
        .await
        .unwrap();
    assert_eq!(
        unregistered.report_issues,
        [CaptureReportIssue::UnregisteredSource]
    );
    assert!(!unregistered.complete());
    completion.reports.remove("unregistered");

    sqlx::query(
        "WITH content AS (
            INSERT INTO content_objects (byte_length, chunk_count, sha256, source_complete)
            VALUES (1, 1, repeat('a', 64), true) RETURNING content_id
         )
         INSERT INTO content_refs (source_id, event_id, field, content_id)
         SELECT $1, $2, 'task_output', content_id FROM content",
    )
    .bind(EXECUTION)
    .bind(terminal)
    .execute(&mut *tx)
    .await
    .unwrap();
    let truncated = reconcile(&mut tx, &admitted, position(2), &[RUN.into()], &completion)
        .await
        .unwrap();
    assert_eq!(
        truncated.sources[1].gaps,
        [CaptureEndGap::IncompleteContent]
    );
}
