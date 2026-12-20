//! Verify finite producer reports against a disposable PostgreSQL Journal.

use memscope_core::evidence::EventFilter;
use memscope_core::journal::{
    CaptureCompletion, CaptureReconciliation, CaptureSource, CaptureSources,
};
use memscope_core::{Error, Journal};
use memscope_protocol::coverage::{CaptureGapReason, ProducerSequence};
use memscope_protocol::evidence::JournalPosition;
use memscope_protocol::observation::EventBatch;
use serde_json::{Value, json};
use sqlx::{ConnectOptions, PgPool};

const BACKEND: &str = "backend-source";
const EXECUTION: &str = "execution-source";
const WRITE: &str = "capture-test-backend-token";
const TASK: &str = "capture-test-execution-token";
const READ: &str = "capture-test-read-credential";
const PRODUCER: &str = "00000000-0000-4000-8000-000000000010";
const EPOCH: &str = "00000000-0000-4000-8000-000000000020";
const LATER_EPOCH: &str = "00000000-0000-4000-8000-000000000021";

/// Prepare a Journal with distinct read and source grants.
async fn open(pool: &PgPool) -> Journal {
    Journal::open(
        pool.connect_options().to_url_lossy().as_str(),
        CaptureSources {
            sdk: None,
            execution_capture: memscope_protocol::sdk::ExecutionCapture {
                input: true,
                output: true,
                request: true,
            },
            backend: CaptureSource {
                id: BACKEND.into(),
                ingest_token: WRITE.into(),
            },
            execution: CaptureSource {
                id: EXECUTION.into(),
                ingest_token: TASK.into(),
            },
            backend_profile: None,
            native_write_scope: None,
            execution_authentication: None,
            complete_context_mapping: false,
        },
        READ.into(),
    )
    .await
    .expect("open isolated Journal")
}

/// Assign a distinct stable UUID to one fixture item.
fn identity(index: u8) -> String {
    format!("00000000-0000-4000-8000-{index:012x}")
}

/// Capture one observation under the selected producer epoch.
fn event(index: u8, epoch: &str, sequence: i64, payload: Value) -> Value {
    json!({
        "event_id": identity(index),
        "producer_id": PRODUCER,
        "producer_epoch": epoch,
        "sequence": sequence.to_string(),
        "session_id": "capture-session",
        "run_id": identity(40),
        "payload": payload,
    })
}

/// Capture a native search with its own operation identity.
fn retrieval(index: u8, epoch: &str, sequence: i64) -> Value {
    let mut observation = event(
        index,
        epoch,
        sequence,
        json!({"kind": "retrieval", "query": "memory", "hits": []}),
    );
    observation["operation_id"] = json!(format!("00000000-0000-4000-9000-{index:012x}"));
    observation
}

/// Capture one delivery report for the primary stream.
fn gap(index: u8, sequence: i64, reason: CaptureGapReason) -> Value {
    json!({
        "gap_id": identity(index),
        "producer_id": PRODUCER,
        "producer_epoch": EPOCH,
        "first_sequence": sequence.to_string(),
        "last_sequence": sequence.to_string(),
        "reason": reason,
    })
}

/// Commit fixture evidence under the real source grant.
async fn append(journal: &Journal, token: &str, events: Vec<Value>, gaps: Vec<Value>) {
    let batch: EventBatch = serde_json::from_value(json!({
        "schema_version": 1,
        "events": events,
        "gaps": gaps,
    }))
    .expect("valid capture batch");
    journal.append(token, batch).await.expect("commit batch");
}

/// Read the cut the Journal actually knows, including reports without observations.
async fn current(journal: &Journal) -> JournalPosition {
    journal
        .event_page(READ, EventFilter::ALL, None, None)
        .await
        .expect("read timeline")
        .through
        .try_into()
        .expect("valid Journal cut")
}

/// Form a private claim with an optional last sequence for the primary stream.
fn claim(last_sequence: Option<i64>) -> CaptureCompletion<'static> {
    CaptureCompletion {
        source_id: BACKEND,
        producer_id: PRODUCER,
        producer_epoch: EPOCH,
        last_allocated_sequence: last_sequence.map(|last| {
            ProducerSequence::try_from(last.to_string()).expect("valid fixture sequence")
        }),
    }
}

#[sqlx::test(migrations = false)]
#[ignore = "run scripts/check journal for isolated PostgreSQL"]
async fn compares_only_the_claimed_stream_and_fixed_boundary(pool: PgPool) {
    let journal = open(&pool).await;
    append(
        &journal,
        WRITE,
        vec![retrieval(0, EPOCH, 0), retrieval(2, LATER_EPOCH, 1)],
        vec![gap(8, 1, CaptureGapReason::AcknowledgementUnconfirmed)],
    )
    .await;
    append(
        &journal,
        TASK,
        vec![event(
            1,
            EPOCH,
            1,
            json!({"kind": "task_result", "outcome": "completed"}),
        )],
        vec![],
    )
    .await;
    let before = current(&journal).await;
    let expected_before = CaptureReconciliation {
        observed: 1,
        missing: 1,
        definite_loss_reported: false,
        unconfirmed_acknowledgement_reported: true,
        beyond_end: false,
    };
    assert_eq!(
        journal
            .reconcile_capture(READ, before, claim(Some(1)))
            .await
            .unwrap(),
        expected_before,
    );

    append(&journal, WRITE, vec![retrieval(1, EPOCH, 1)], vec![]).await;
    let reconciled = journal
        .reconcile_capture(READ, current(&journal).await, claim(Some(1)))
        .await
        .unwrap();
    assert_eq!(
        reconciled,
        CaptureReconciliation {
            observed: 2,
            missing: 0,
            ..expected_before
        }
    );

    append(
        &journal,
        WRITE,
        vec![retrieval(3, EPOCH, 3)],
        vec![gap(9, 2, CaptureGapReason::QueueFull)],
    )
    .await;
    assert_eq!(
        journal
            .reconcile_capture(READ, before, claim(Some(1)))
            .await
            .unwrap(),
        expected_before,
    );
    let after = current(&journal).await;
    assert_eq!(
        journal
            .reconcile_capture(READ, after, claim(Some(2)))
            .await
            .unwrap(),
        CaptureReconciliation {
            observed: 2,
            missing: 1,
            definite_loss_reported: true,
            unconfirmed_acknowledgement_reported: true,
            beyond_end: true,
        }
    );
    let largest = journal
        .reconcile_capture(READ, after, claim(Some(i64::MAX)))
        .await
        .unwrap();
    assert_eq!(
        (largest.observed, largest.missing),
        (3, 9_223_372_036_854_775_805)
    );
    assert!(!largest.beyond_end);
}

#[sqlx::test(migrations = false)]
#[ignore = "run scripts/check journal for isolated PostgreSQL"]
async fn treats_an_empty_claim_as_an_assertion_and_requires_read_access(pool: PgPool) {
    let journal = open(&pool).await;
    let empty = current(&journal).await;
    assert_eq!(
        journal
            .reconcile_capture(READ, empty, claim(None))
            .await
            .unwrap(),
        CaptureReconciliation {
            observed: 0,
            missing: 0,
            definite_loss_reported: false,
            unconfirmed_acknowledgement_reported: false,
            beyond_end: false,
        }
    );

    append(
        &journal,
        WRITE,
        vec![],
        vec![gap(9, 0, CaptureGapReason::CaptureFailed)],
    )
    .await;
    let after = current(&journal).await;
    let report = journal
        .reconcile_capture(READ, after, claim(None))
        .await
        .unwrap();
    assert!(report.beyond_end);
    assert!(!report.definite_loss_reported);

    assert!(matches!(
        journal.reconcile_capture(WRITE, after, claim(None)).await,
        Err(Error::Unauthorized)
    ));
    assert!(matches!(
        journal
            .reconcile_capture(
                READ,
                after,
                CaptureCompletion {
                    source_id: "other-source",
                    ..claim(None)
                }
            )
            .await,
        Err(Error::NotFound)
    ));
    assert!(matches!(
        journal
            .reconcile_capture(
                READ,
                after,
                CaptureCompletion {
                    producer_epoch: "invalid-epoch",
                    ..claim(None)
                }
            )
            .await,
        Err(Error::InvalidEvidenceRequest)
    ));
    let future = JournalPosition::try_from("9999".to_owned()).unwrap();
    assert!(matches!(
        journal.reconcile_capture(READ, future, claim(None)).await,
        Err(Error::InvalidEvidenceRequest)
    ));
}
