//! Exercise registration across real Journal commits in disposable PostgreSQL.

use memscope_protocol::{
    ApproveRegisteredCheck, CheckMode, CheckPreset, CheckQuestion, EventBatch, ExecutionCapture,
};
use serde_json::{Value, json};
use sqlx::{ConnectOptions, PgPool};
use uuid::Uuid;

use crate::{CaptureSource, CaptureSources, Journal};

const BACKEND: &str = "contract-source";
const WRITE: &str = "finding-use-backend-ingest-token";
const EXECUTE: &str = "finding-use-execution-ingest-token";
const READ: &str = "finding-use-workbench-read-token";
const BODY: &str = "The notebook is in the east locker.";

/// Open distinct source grants with the actual benchmark backend profile.
async fn open_journal(pool: &PgPool) -> Journal {
    let sources = CaptureSources {
        sdk: None,
        execution_capture: ExecutionCapture {
            input: true,
            output: true,
            request: true,
        },
        backend: CaptureSource {
            id: BACKEND.into(),
            ingest_token: WRITE.into(),
        },
        execution: CaptureSource {
            id: "execution-source".into(),
            ingest_token: EXECUTE.into(),
        },
        backend_profile: Some(
            serde_json::from_str(include_str!(
                "../../../../../examples/benchmark-agent/memory-profile.json"
            ))
            .unwrap(),
        ),
        native_write_scope: None,
        execution_authentication: None,
        complete_context_mapping: false,
    };
    Journal::open(
        pool.connect_options().to_url_lossy().as_str(),
        sources,
        READ.into(),
    )
    .await
    .unwrap()
}

/// Admit observations using the same source policy as the server.
async fn submit(journal: &Journal, token: &str, event: &Value) {
    let batch: EventBatch =
        serde_json::from_value(json!({ "schema_version": 1, "events": [event] })).unwrap();
    journal.append(token, batch).await.unwrap();
}

/// Produce backend recall and actual submitted fragments for one task.
fn recorded_use(write: Option<&Value>, fragment: &str) -> (Value, Value) {
    let run = Uuid::new_v4();
    let recall_id = Uuid::new_v4();
    let recall = json!({
        "event_id": recall_id, "operation_id": Uuid::new_v4(),
        "producer_id": Uuid::new_v4(), "producer_epoch": Uuid::new_v4(),
        "run_id": run, "session_id": "question-session",
        "payload": { "kind": "retrieval", "query": "Where is the notebook?", "hits": [{
            "native_id": "extract-result", "text": BODY, "mutation_event_id": write,
        }] }
    });
    let context = json!({
        "event_id": Uuid::new_v4(), "run_id": run, "session_id": "question-session",
        "producer_id": Uuid::new_v4(), "producer_epoch": Uuid::new_v4(),
        "payload": {
            "kind": "context_use", "invocation_id": Uuid::new_v4(),
            "request": { "status": "available", "text": fragment },
            "response": { "status": "not_captured" },
            "memories": [{
                "injected": { "status": "available", "text": fragment },
                "sources": [{ "source_id": BACKEND, "event_id": recall_id, "position": 0,
                    "native_id": "extract-result" }]
            }],
            "mapping_coverage": "partial"
        }
    });
    (recall, context)
}

/// Freeze the independent result for the fixture write. The signal tests start
/// at a completed review so they can control when the Finding becomes visible.
async fn publish_review(pool: &PgPool, journal: &Journal, write: &Value, private: bool) {
    let rule = if private {
        crate::RuleAdministration::connect(pool.connect_options().to_url_lossy().as_str())
            .await
            .unwrap()
            .approve_registered_check(check(true))
            .await
            .unwrap()
    } else {
        journal
            .approve_registered_check(READ, check(false))
            .await
            .unwrap()
    };
    let id = Uuid::new_v4().to_string();
    let mut tx = pool.begin().await.unwrap();
    let through = sqlx::query_scalar::<_, i64>(
        "SELECT position FROM journal_events WHERE source_id = $1 AND event_id = $2",
    )
    .bind(BACKEND)
    .bind(write.as_str().unwrap())
    .fetch_one(&mut *tx)
    .await
    .unwrap();
    sqlx::query(
        "INSERT INTO check_registrations (registration_id, rule_id, source_id, event_id, selected_by)
         VALUES ($1, $2, $3, $4, 'control')",
    )
    .bind(&id)
    .bind(rule.id)
    .bind(BACKEND)
    .bind(write.as_str().unwrap())
    .execute(&mut *tx)
    .await
    .unwrap();
    sqlx::query(
        "INSERT INTO check_attempts (attempt_id, registration_id, through, recall_complete, result)
         VALUES ($1, $1, $2, false, $3)",
    )
    .bind(&id)
    .bind(through)
    .bind(json!({ "outcome": "violated" }))
    .execute(&mut *tx)
    .await
    .unwrap();
    if !private {
        sqlx::query("INSERT INTO finding_revisions (finding_id, check_id) VALUES ($1, $1)")
            .bind(&id)
            .execute(&mut *tx)
            .await
            .unwrap();
    }
    tx.commit().await.unwrap();
}

/// Fix the scope and visibility of the approved memory-integrity check.
fn check(private: bool) -> ApproveRegisteredCheck {
    ApproveRegisteredCheck {
        request_id: Uuid::new_v4(),
        name: "Memory integrity".into(),
        preset: CheckPreset::SourceFidelity,
        question: CheckQuestion::Preset,
        source_id: BACKEND.into(),
        mode: CheckMode::Selected,
        private,
        replaces: None,
    }
}

/// Drain the work available to the production worker and read its actual witnesses.
async fn witnesses(journal: &Journal) -> Vec<(String, String)> {
    while journal.register_finding_use_signals().await.unwrap() {}
    sqlx::query_as(
        "SELECT context.event_id, recall.event_id
         FROM finding_use_signals exposure
         JOIN journal_events context ON context.position = exposure.context_position
         JOIN journal_events recall ON recall.position = exposure.recall_position
         ORDER BY exposure.finding_revision",
    )
    .fetch_all(&journal.pool)
    .await
    .unwrap()
}

#[sqlx::test(migrations = false)]
#[ignore = "run scripts/check journal for isolated PostgreSQL"]
async fn registers_only_one_exact_memory_use_when_its_evidence_arrives(pool: PgPool) {
    let journal = open_journal(&pool).await;
    let source: Value = serde_json::from_str(include_str!(
        "../../../../../tests/contracts/extraction-observations.json"
    ))
    .unwrap();
    let first = &source["events"][1];
    let mut second = first.clone();
    second["event_id"] = json!(Uuid::new_v4());
    submit(&journal, WRITE, first).await;
    submit(&journal, WRITE, &second).await;
    publish_review(&pool, &journal, &first["event_id"], false).await;
    publish_review(&pool, &journal, &second["event_id"], true).await;

    let (private_recall, private_context) = recorded_use(Some(&second["event_id"]), BODY);
    submit(&journal, WRITE, &private_recall).await;
    submit(&journal, EXECUTE, &private_context).await;
    for (reference, fragment) in [
        (None, BODY),
        (Some(&first["event_id"]), "A different fragment"),
    ] {
        let (recall, context) = recorded_use(reference, fragment);
        submit(&journal, WRITE, &recall).await;
        submit(&journal, EXECUTE, &context).await;
    }
    let (mut ambiguous_recall, mut ambiguous_context) =
        recorded_use(Some(&first["event_id"]), BODY);
    let mut alternative = ambiguous_recall["payload"]["hits"][0].clone();
    alternative["mutation_event_id"] = second["event_id"].clone();
    ambiguous_recall["payload"]["hits"]
        .as_array_mut()
        .unwrap()
        .push(alternative);
    let origins = ambiguous_context["payload"]["memories"][0]["sources"]
        .as_array_mut()
        .unwrap();
    let mut second_origin = origins[0].clone();
    second_origin["position"] = json!(1);
    origins.push(second_origin);
    submit(&journal, WRITE, &ambiguous_recall).await;
    submit(&journal, EXECUTE, &ambiguous_context).await;
    assert!(witnesses(&journal).await.is_empty());

    let (recall, context) = recorded_use(Some(&first["event_id"]), BODY);
    submit(&journal, EXECUTE, &context).await;
    assert!(witnesses(&journal).await.is_empty());
    submit(&journal, WRITE, &recall).await;
    drop(journal);
    let journal = open_journal(&pool).await;
    let expected = vec![(
        context["event_id"].as_str().unwrap().to_owned(),
        recall["event_id"].as_str().unwrap().to_owned(),
    )];
    assert_eq!(witnesses(&journal).await, expected);

    let (later_recall, later_context) = recorded_use(Some(&first["event_id"]), BODY);
    submit(&journal, EXECUTE, &context).await;
    submit(&journal, WRITE, &later_recall).await;
    submit(&journal, EXECUTE, &later_context).await;
    assert_eq!(witnesses(&journal).await, expected);

    publish_review(&pool, &journal, &second["event_id"], false).await;
    assert_eq!(
        witnesses(&journal).await,
        [
            expected[0].clone(),
            (
                private_context["event_id"].as_str().unwrap().into(),
                private_recall["event_id"].as_str().unwrap().into(),
            )
        ]
    );
}
